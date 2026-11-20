"""Pruebas del modelo Invitation frente a la tabla invitations del modelo v0.6."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import DateTime, String, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Invitation, TaskList, User

TABLE = Invitation.__table__
NOW = datetime.now(timezone.utc)


def add_shared_list(session: Session) -> TaskList:
    owner = User(username="ana", email="ana@example.com", password_hash="hash")
    task_list = TaskList(name="Equipo", list_type="shared", owner=owner)
    session.add(task_list)
    session.flush()
    return task_list


def add_user(session: Session, name: str = "luis") -> User:
    user = User(username=name, email=f"{name}@example.com", password_hash="hash")
    session.add(user)
    session.flush()
    return user


def invite(task_list: TaskList, user: User, status: str = "pending") -> Invitation:
    responded_at = None if status == "pending" else NOW
    return Invitation(
        task_list=task_list, invited_user=user, status=status, responded_at=responded_at
    )


# ---------- Estructura (sin base de datos)


def test_columns_match_the_reference_sql() -> None:
    expected = {
        "id": (False,),
        "list_id": (False,),
        "invited_user_id": (False,),
        "status": (False, String, 20),
        "created_at": (False, DateTime),
        "responded_at": (True, DateTime),
    }
    assert list(TABLE.columns.keys()) == list(expected)
    for name, (nullable, *kind) in expected.items():
        column = TABLE.columns[name]
        assert column.nullable is nullable, name
        if kind:
            assert isinstance(column.type, kind[0]), name
        if len(kind) == 2:
            assert column.type.length == kind[1], name


def test_both_foreign_keys_cascade() -> None:
    targets = {
        fk.parent.name: (fk.target_fullname, fk.ondelete) for fk in TABLE.foreign_keys
    }
    assert targets == {
        "list_id": ("task_lists.id", "CASCADE"),
        "invited_user_id": ("users.id", "CASCADE"),
    }


def test_constraint_and_index_names_match_the_reference_sql() -> None:
    names = {c.name for c in TABLE.constraints}
    assert {
        "invitations_pkey",
        "invitations_list_id_fkey",
        "invitations_invited_user_id_fkey",
        "ck_invitations_status",
        "ck_invitations_responded",
    } <= names
    indexes = {i.name: i.unique for i in TABLE.indexes}
    assert indexes == {"uq_invitations_active": True, "ix_invitations_user": False}


# ---------- Comportamiento en PostgreSQL (nexora_test, esquema temporal)


@pytest.mark.integration
def test_insert_applies_server_defaults(model_session: Session) -> None:
    invitation = Invitation(
        task_list=add_shared_list(model_session), invited_user=add_user(model_session)
    )
    model_session.add(invitation)
    model_session.flush()
    model_session.refresh(invitation)

    assert invitation.status == "pending"
    assert invitation.responded_at is None
    assert invitation.created_at is not None


@pytest.mark.integration
def test_status_only_allows_known_values(model_session: Session) -> None:
    model_session.add(
        invite(add_shared_list(model_session), add_user(model_session), status="expired")
    )
    with pytest.raises(IntegrityError, match="ck_invitations_status"):
        model_session.flush()


@pytest.mark.integration
def test_pending_invitation_cannot_have_responded_at(model_session: Session) -> None:
    invitation = invite(add_shared_list(model_session), add_user(model_session))
    invitation.responded_at = NOW
    model_session.add(invitation)
    with pytest.raises(IntegrityError, match="ck_invitations_responded"):
        model_session.flush()


@pytest.mark.integration
def test_answered_invitation_needs_responded_at(model_session: Session) -> None:
    invitation = invite(add_shared_list(model_session), add_user(model_session), "accepted")
    invitation.responded_at = None
    model_session.add(invitation)
    with pytest.raises(IntegrityError, match="ck_invitations_responded"):
        model_session.flush()


@pytest.mark.integration
@pytest.mark.parametrize(
    ("first", "second"),
    [("pending", "pending"), ("pending", "accepted"), ("accepted", "pending")],
)
def test_at_most_one_active_invitation_per_list_and_person(
    model_session: Session, first: str, second: str
) -> None:
    task_list, luis = add_shared_list(model_session), add_user(model_session)
    model_session.add(invite(task_list, luis, first))
    model_session.flush()

    model_session.add(invite(task_list, luis, second))
    with pytest.raises(IntegrityError, match="uq_invitations_active"):
        model_session.flush()


@pytest.mark.integration
def test_closed_invitations_do_not_block_a_new_one(model_session: Session) -> None:
    task_list, luis = add_shared_list(model_session), add_user(model_session)
    for status in ("rejected", "cancelled", "removed", "pending"):
        model_session.add(invite(task_list, luis, status))
    model_session.flush()


@pytest.mark.integration
def test_deleting_the_list_deletes_its_invitations(model_session: Session) -> None:
    task_list = add_shared_list(model_session)
    model_session.add(invite(task_list, add_user(model_session)))
    model_session.flush()
    model_session.expunge_all()

    model_session.execute(delete(TaskList).where(TaskList.id == task_list.id))
    assert model_session.scalar(select(func.count()).select_from(Invitation)) == 0
