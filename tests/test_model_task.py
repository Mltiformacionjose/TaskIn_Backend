"""Pruebas del modelo Task frente a la tabla tasks del modelo v0.6, con la
propuesta v0.8 (migración 0004: papelera y autor que puede eliminar su cuenta)."""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import Date, DateTime, String, Text, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Task, TaskList, User

TABLE = Task.__table__


def add_list(session: Session, name: str = "ana") -> TaskList:
    owner = User(username=name, email=f"{name}@example.com", password_hash="hash")
    task_list = TaskList(name="Casa", list_type="personal", owner=owner)
    session.add(task_list)
    session.flush()
    return task_list


def make_task(task_list: TaskList, **overrides: object) -> Task:
    values: dict[str, object] = {
        "title": "Comprar pan",
        "task_list": task_list,
        "creator": task_list.owner,
    }
    values.update(overrides)
    return Task(**values)


# ---------- Estructura (sin base de datos)


def test_columns_match_the_reference_sql() -> None:
    expected = {
        "id": (False,),
        "list_id": (False,),
        "title": (False, String, 150),
        "description": (True, Text),
        "due_date": (True, Date),
        "status": (False, String, 20),
        "creator_id": (True,),  # v0.8 (RF-07)
        "completed_at": (True, DateTime),
        "created_at": (False, DateTime),
        "updated_at": (False, DateTime),
        "deleted_at": (True, DateTime),  # v0.8 (RF-30)
        "deleted_by_id": (True,),
    }
    assert list(TABLE.columns.keys()) == list(expected)
    for name, (nullable, *kind) in expected.items():
        column = TABLE.columns[name]
        assert column.nullable is nullable, name
        if kind:
            assert isinstance(column.type, kind[0]), name
        if len(kind) == 2:
            assert column.type.length == kind[1], name


def test_foreign_keys_cascade_from_the_list_and_keep_the_task_without_author() -> None:
    (list_fk,) = TABLE.columns["list_id"].foreign_keys
    (creator_fk,) = TABLE.columns["creator_id"].foreign_keys
    (deleted_by_fk,) = TABLE.columns["deleted_by_id"].foreign_keys
    assert (list_fk.target_fullname, list_fk.ondelete) == ("task_lists.id", "CASCADE")
    assert (creator_fk.target_fullname, creator_fk.ondelete) == ("users.id", "SET NULL")
    assert (deleted_by_fk.target_fullname, deleted_by_fk.ondelete) == ("users.id", "SET NULL")


def test_constraint_and_index_names_match_the_reference_sql() -> None:
    names = {c.name for c in TABLE.constraints}
    assert {
        "tasks_pkey",
        "tasks_list_id_fkey",
        "tasks_creator_id_fkey",
        "ck_tasks_title",
        "ck_tasks_status",
        "ck_tasks_completed",
        "tasks_deleted_by_id_fkey",
        "ck_tasks_deleted",
    } <= names
    assert {i.name for i in TABLE.indexes} == {"ix_tasks_list_status", "ix_tasks_creator", "ix_tasks_deleted"}


def test_updated_at_is_refreshed_on_orm_updates() -> None:
    assert TABLE.columns["updated_at"].onupdate is not None


# ---------- Comportamiento en PostgreSQL (taskin_test, esquema temporal)


@pytest.mark.integration
def test_insert_applies_server_defaults(model_session: Session) -> None:
    task = make_task(add_list(model_session))
    model_session.add(task)
    model_session.flush()
    model_session.refresh(task)

    assert task.status == "todo"
    assert task.completed_at is None
    assert task.created_at is not None
    assert task.updated_at is not None


@pytest.mark.integration
def test_status_only_allows_known_values(model_session: Session) -> None:
    model_session.add(make_task(add_list(model_session), status="blocked"))
    with pytest.raises(IntegrityError, match="ck_tasks_status"):
        model_session.flush()


@pytest.mark.integration
@pytest.mark.parametrize("title", ["", "   "])
def test_title_cannot_be_blank(model_session: Session, title: str) -> None:
    model_session.add(make_task(add_list(model_session), title=title))
    with pytest.raises(IntegrityError, match="ck_tasks_title"):
        model_session.flush()


@pytest.mark.integration
def test_done_task_needs_completed_at(model_session: Session) -> None:
    model_session.add(make_task(add_list(model_session), status="done"))
    with pytest.raises(IntegrityError, match="ck_tasks_completed"):
        model_session.flush()


@pytest.mark.integration
def test_open_task_cannot_have_completed_at(model_session: Session) -> None:
    model_session.add(
        make_task(add_list(model_session), completed_at=datetime.now(timezone.utc))
    )
    with pytest.raises(IntegrityError, match="ck_tasks_completed"):
        model_session.flush()


@pytest.mark.integration
def test_done_task_with_completed_at_and_due_date_is_valid(model_session: Session) -> None:
    model_session.add(
        make_task(
            add_list(model_session),
            status="done",
            completed_at=datetime.now(timezone.utc),
            due_date=date(2026, 12, 1),
        )
    )
    model_session.flush()


@pytest.mark.integration
def test_deleting_the_list_deletes_its_tasks(model_session: Session) -> None:
    task_list = add_list(model_session)
    task = make_task(task_list)
    model_session.add(task)
    model_session.flush()
    task_id = task.id
    model_session.expunge_all()

    model_session.execute(delete(TaskList).where(TaskList.id == task_list.id))
    assert model_session.get(Task, task_id) is None


@pytest.mark.integration
def test_deleting_the_creator_keeps_the_task_without_author(model_session: Session) -> None:
    """v0.8 (RF-07): la tarea sigue en la lista, con creator_id y deleted_by_id a NULL."""
    task_list = add_list(model_session)
    shared = TaskList(name="Equipo", list_type="shared", owner=task_list.owner)
    other = User(username="luis", email="luis@example.com", password_hash="hash")
    model_session.add_all([shared, other])
    model_session.flush()
    task = make_task(shared, creator=other, deleted_at=datetime.now(timezone.utc), deleted_by_id=other.id)
    model_session.add(task)
    model_session.flush()
    task_id = task.id
    model_session.expunge_all()

    model_session.execute(delete(User).where(User.id == other.id))
    kept = model_session.get(Task, task_id)
    assert (kept.creator_id, kept.deleted_by_id) == (None, None)
    assert kept.deleted_at is not None


@pytest.mark.integration
def test_deleted_by_needs_deleted_at(model_session: Session) -> None:
    task_list = add_list(model_session)
    model_session.add(make_task(task_list, deleted_by_id=task_list.owner_id))
    with pytest.raises(IntegrityError, match="ck_tasks_deleted"):
        model_session.flush()
