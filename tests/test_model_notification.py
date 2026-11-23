"""Pruebas del modelo Notification frente a la tabla notifications del modelo v0.6."""

import pytest
from sqlalchemy import DateTime, String, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Invitation, Notification, Task, TaskList, User

TABLE = Notification.__table__


@pytest.fixture
def world(model_session: Session) -> dict[str, object]:
    """Una lista compartida de ana con una tarea y una invitación pendiente a luis."""
    ana = User(username="ana", email="ana@example.com", password_hash="hash")
    luis = User(username="luis", email="luis@example.com", password_hash="hash")
    task_list = TaskList(name="Equipo", list_type="shared", owner=ana)
    task = Task(title="Preparar la entrega", task_list=task_list, creator=ana)
    invitation = Invitation(task_list=task_list, invited_user=luis)
    model_session.add_all([task, invitation])
    model_session.flush()
    return {"luis": luis, "task": task, "invitation": invitation}


def count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Notification))


# ---------- Estructura (sin base de datos)


def test_columns_match_the_reference_sql() -> None:
    expected = {
        "id": (False,),
        "user_id": (False,),
        "notification_type": (False, String, 30),
        "task_id": (True,),
        "invitation_id": (True,),
        "created_at": (False, DateTime),
        "read_at": (True, DateTime),
    }
    assert list(TABLE.columns.keys()) == list(expected)
    for name, (nullable, *kind) in expected.items():
        column = TABLE.columns[name]
        assert column.nullable is nullable, name
        if kind:
            assert isinstance(column.type, kind[0]), name
        if len(kind) == 2:
            assert column.type.length == kind[1], name


def test_all_foreign_keys_cascade() -> None:
    targets = {
        fk.parent.name: (fk.target_fullname, fk.ondelete) for fk in TABLE.foreign_keys
    }
    assert targets == {
        "user_id": ("users.id", "CASCADE"),
        "task_id": ("tasks.id", "CASCADE"),
        "invitation_id": ("invitations.id", "CASCADE"),
    }


def test_constraint_and_index_names_match_the_reference_sql() -> None:
    names = {c.name for c in TABLE.constraints}
    assert {
        "notifications_pkey",
        "notifications_user_id_fkey",
        "notifications_task_id_fkey",
        "notifications_invitation_id_fkey",
        "ck_notifications_type",
        "ck_notifications_target",
    } <= names
    indexes = {i.name: i.unique for i in TABLE.indexes}
    assert indexes == {"ix_notifications_user": False, "uq_notifications_overdue": True}


# ---------- Comportamiento en PostgreSQL (taskin_test, esquema temporal)


@pytest.mark.integration
@pytest.mark.parametrize("kind", ["task_assigned", "task_overdue"])
def test_task_notifications_point_to_a_task(
    model_session: Session, world: dict, kind: str
) -> None:
    notification = Notification(user=world["luis"], notification_type=kind, task=world["task"])
    model_session.add(notification)
    model_session.flush()
    model_session.refresh(notification)

    assert notification.created_at is not None
    assert notification.read_at is None


@pytest.mark.integration
def test_invitation_notification_points_to_an_invitation(
    model_session: Session, world: dict
) -> None:
    model_session.add(
        Notification(
            user=world["luis"],
            notification_type="invitation_received",
            invitation=world["invitation"],
        )
    )
    model_session.flush()


@pytest.mark.integration
def test_type_only_allows_known_values(model_session: Session, world: dict) -> None:
    model_session.add(
        Notification(user=world["luis"], notification_type="task_done", task=world["task"])
    )
    # Un tipo desconocido incumple también ck_notifications_target, y
    # PostgreSQL informa de la primera restricción que evalúa.
    with pytest.raises(IntegrityError, match="ck_notifications_(type|target)"):
        model_session.flush()


@pytest.mark.integration
@pytest.mark.parametrize(
    ("kind", "with_task", "with_invitation"),
    [
        ("task_assigned", False, False),
        ("task_assigned", True, True),
        ("task_overdue", False, True),
        ("invitation_received", False, False),
        ("invitation_received", True, True),
        ("invitation_received", True, False),
    ],
)
def test_target_must_match_the_type(
    model_session: Session, world: dict, kind: str, with_task: bool, with_invitation: bool
) -> None:
    model_session.add(
        Notification(
            user=world["luis"],
            notification_type=kind,
            task=world["task"] if with_task else None,
            invitation=world["invitation"] if with_invitation else None,
        )
    )
    with pytest.raises(IntegrityError, match="ck_notifications_target"):
        model_session.flush()


@pytest.mark.integration
def test_only_one_overdue_notification_per_person_and_task(
    model_session: Session, world: dict
) -> None:
    for _ in range(2):
        model_session.add(
            Notification(user=world["luis"], notification_type="task_overdue", task=world["task"])
        )
    with pytest.raises(IntegrityError, match="uq_notifications_overdue"):
        model_session.flush()


@pytest.mark.integration
def test_repeated_assignment_notifications_are_allowed(
    model_session: Session, world: dict
) -> None:
    for _ in range(2):
        model_session.add(
            Notification(user=world["luis"], notification_type="task_assigned", task=world["task"])
        )
    model_session.flush()

    assert count(model_session) == 2


@pytest.mark.integration
def test_deleting_the_task_deletes_its_notifications(
    model_session: Session, world: dict
) -> None:
    model_session.add(
        Notification(user=world["luis"], notification_type="task_assigned", task=world["task"])
    )
    model_session.flush()
    task_id = world["task"].id
    model_session.expunge_all()

    model_session.execute(delete(Task).where(Task.id == task_id))
    assert count(model_session) == 0


@pytest.mark.integration
def test_deleting_the_invitation_deletes_its_notification(
    model_session: Session, world: dict
) -> None:
    model_session.add(
        Notification(
            user=world["luis"],
            notification_type="invitation_received",
            invitation=world["invitation"],
        )
    )
    model_session.flush()
    invitation_id = world["invitation"].id
    model_session.expunge_all()

    model_session.execute(delete(Invitation).where(Invitation.id == invitation_id))
    assert count(model_session) == 0
