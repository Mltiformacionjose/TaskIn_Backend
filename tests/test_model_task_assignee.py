"""Pruebas del modelo TaskAssignee frente a la tabla task_assignees del modelo v0.6."""

import pytest
from sqlalchemy import DateTime, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Task, TaskAssignee, TaskList, User

TABLE = TaskAssignee.__table__


def add_task(session: Session) -> Task:
    owner = User(username="ana", email="ana@example.com", password_hash="hash")
    task_list = TaskList(name="Equipo", list_type="shared", owner=owner)
    task = Task(title="Preparar la entrega", task_list=task_list, creator=owner)
    session.add(task)
    session.flush()
    return task


def add_user(session: Session, name: str) -> User:
    user = User(username=name, email=f"{name}@example.com", password_hash="hash")
    session.add(user)
    session.flush()
    return user


def count_assignees(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(TaskAssignee))


# ---------- Estructura (sin base de datos)


def test_columns_and_composite_primary_key() -> None:
    assert list(TABLE.columns.keys()) == ["task_id", "user_id", "assigned_at"]
    assert [c.name for c in TABLE.primary_key.columns] == ["task_id", "user_id"]
    assigned_at = TABLE.columns["assigned_at"]
    assert assigned_at.nullable is False
    assert isinstance(assigned_at.type, DateTime)


def test_both_foreign_keys_cascade() -> None:
    targets = {
        fk.parent.name: (fk.target_fullname, fk.ondelete) for fk in TABLE.foreign_keys
    }
    assert targets == {
        "task_id": ("tasks.id", "CASCADE"),
        "user_id": ("users.id", "CASCADE"),
    }


def test_constraint_and_index_names_match_the_reference_sql() -> None:
    names = {c.name for c in TABLE.constraints}
    assert {
        "task_assignees_pkey",
        "task_assignees_task_id_fkey",
        "task_assignees_user_id_fkey",
    } <= names
    assert {i.name for i in TABLE.indexes} == {"ix_task_assignees_user"}


# ---------- Comportamiento en PostgreSQL (nexora_test, esquema temporal)


@pytest.mark.integration
def test_insert_applies_assigned_at(model_session: Session) -> None:
    assignee = TaskAssignee(task=add_task(model_session), user=add_user(model_session, "luis"))
    model_session.add(assignee)
    model_session.flush()
    model_session.refresh(assignee)

    assert assignee.assigned_at is not None


@pytest.mark.integration
def test_a_task_can_have_several_assignees(model_session: Session) -> None:
    task = add_task(model_session)
    model_session.add_all(
        [TaskAssignee(task=task, user=add_user(model_session, n)) for n in ("luis", "eva")]
    )
    model_session.flush()

    assert count_assignees(model_session) == 2


@pytest.mark.integration
def test_the_same_person_cannot_be_assigned_twice(model_session: Session) -> None:
    task = add_task(model_session)
    luis = add_user(model_session, "luis")
    model_session.add(TaskAssignee(task_id=task.id, user_id=luis.id))
    model_session.flush()
    model_session.expunge_all()

    model_session.add(TaskAssignee(task_id=task.id, user_id=luis.id))
    with pytest.raises(IntegrityError, match="task_assignees_pkey"):
        model_session.flush()


@pytest.mark.integration
def test_deleting_the_task_deletes_its_assignments(model_session: Session) -> None:
    task = add_task(model_session)
    model_session.add(TaskAssignee(task=task, user=add_user(model_session, "luis")))
    model_session.flush()
    model_session.expunge_all()

    model_session.execute(delete(Task).where(Task.id == task.id))
    assert count_assignees(model_session) == 0


@pytest.mark.integration
def test_deleting_the_person_deletes_their_assignments(model_session: Session) -> None:
    task = add_task(model_session)
    luis = add_user(model_session, "luis")
    model_session.add(TaskAssignee(task=task, user=luis))
    model_session.flush()
    model_session.expunge_all()

    model_session.execute(delete(User).where(User.id == luis.id))
    assert count_assignees(model_session) == 0
