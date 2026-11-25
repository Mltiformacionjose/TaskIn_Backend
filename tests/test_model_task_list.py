"""Pruebas del modelo TaskList frente a la tabla task_lists del modelo v0.6."""

import pytest
from sqlalchemy import Boolean, DateTime, String, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import TaskList, User

TABLE = TaskList.__table__


def add_user(session: Session, name: str = "ana") -> User:
    user = User(username=name, email=f"{name}@example.com", password_hash="hash")
    session.add(user)
    session.flush()
    return user


def make_list(owner: User, **overrides: object) -> TaskList:
    values: dict[str, object] = {"name": "Casa", "list_type": "personal", "owner": owner}
    values.update(overrides)
    return TaskList(**values)


# ---------- Estructura (sin base de datos)


def test_columns_match_the_reference_sql() -> None:
    expected = {
        "id": (False,),
        "name": (False, String, 150),
        "description": (True, String, 500),
        "list_type": (False, String, 20),
        "owner_id": (False,),
        "is_default": (False, Boolean),
        "created_at": (False, DateTime),
        "due_date_required": (False, Boolean),  # v0.8 (RF-28)
        "deleted_at": (True, DateTime),  # v0.8 (RF-18)
    }
    assert list(TABLE.columns.keys()) == list(expected)
    for name, (nullable, *kind) in expected.items():
        column = TABLE.columns[name]
        assert column.nullable is nullable, name
        if kind:
            assert isinstance(column.type, kind[0]), name
        if len(kind) == 2:
            assert column.type.length == kind[1], name


def test_owner_is_a_restrict_foreign_key_to_users() -> None:
    (fk,) = TABLE.columns["owner_id"].foreign_keys
    assert fk.target_fullname == "users.id"
    assert fk.ondelete == "RESTRICT"


def test_constraint_and_index_names_match_the_reference_sql() -> None:
    names = {c.name for c in TABLE.constraints}
    assert {
        "task_lists_pkey",
        "task_lists_owner_id_fkey",
        "ck_task_lists_type",
        "ck_task_lists_name",
        "ck_task_lists_default",
    } <= names
    indexes = {i.name: i.unique for i in TABLE.indexes}
    assert indexes == {
        "ix_task_lists_owner": False,
        "uq_task_lists_default": True,
        "ix_task_lists_deleted": False,
    }


# ---------- Comportamiento en PostgreSQL (taskin_test, esquema temporal)


@pytest.mark.integration
def test_insert_applies_server_defaults(model_session: Session) -> None:
    task_list = make_list(add_user(model_session))
    model_session.add(task_list)
    model_session.flush()
    model_session.refresh(task_list)

    assert task_list.id is not None
    assert task_list.is_default is False
    assert task_list.created_at is not None
    assert task_list.owner.username == "ana"


@pytest.mark.integration
def test_list_type_only_allows_personal_or_shared(model_session: Session) -> None:
    model_session.add(make_list(add_user(model_session), list_type="team"))
    with pytest.raises(IntegrityError, match="ck_task_lists_type"):
        model_session.flush()


@pytest.mark.integration
@pytest.mark.parametrize("name", ["", "   "])
def test_name_cannot_be_blank(model_session: Session, name: str) -> None:
    model_session.add(make_list(add_user(model_session), name=name))
    with pytest.raises(IntegrityError, match="ck_task_lists_name"):
        model_session.flush()


@pytest.mark.integration
def test_default_list_must_be_personal(model_session: Session) -> None:
    model_session.add(
        make_list(add_user(model_session), list_type="shared", is_default=True)
    )
    with pytest.raises(IntegrityError, match="ck_task_lists_default"):
        model_session.flush()


@pytest.mark.integration
def test_only_one_default_list_per_person(model_session: Session) -> None:
    owner = add_user(model_session)
    model_session.add(make_list(owner, name="Mis tareas", is_default=True))
    model_session.flush()

    model_session.add(make_list(owner, name="Otra", is_default=True))
    with pytest.raises(IntegrityError, match="uq_task_lists_default"):
        model_session.flush()


@pytest.mark.integration
def test_each_person_has_their_own_default_list(model_session: Session) -> None:
    for name in ("ana", "luis"):
        owner = add_user(model_session, name)
        model_session.add(make_list(owner, name="Mis tareas", is_default=True))
    model_session.flush()


@pytest.mark.integration
def test_many_non_default_lists_are_allowed(model_session: Session) -> None:
    owner = add_user(model_session)
    model_session.add_all(
        [make_list(owner, name=n, list_type=t) for n, t in [("A", "personal"), ("B", "shared")]]
    )
    model_session.flush()


@pytest.mark.integration
def test_owner_with_lists_cannot_be_deleted(model_session: Session) -> None:
    owner = add_user(model_session)
    model_session.add(make_list(owner))
    model_session.flush()

    with pytest.raises(IntegrityError, match="task_lists_owner_id_fkey"):
        model_session.execute(delete(User).where(User.id == owner.id))
