"""Pruebas del modelo Task frente a la tabla tasks del modelo v0.6."""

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
        "creator_id": (False,),
        "completed_at": (True, DateTime),
        "created_at": (False, DateTime),
        "updated_at": (False, DateTime),
    }
    assert list(TABLE.columns.keys()) == list(expected)
    for name, (nullable, *kind) in expected.items():
        column = TABLE.columns[name]
        assert column.nullable is nullable, name
        if kind:
            assert isinstance(column.type, kind[0]), name
        if len(kind) == 2:
            assert column.type.length == kind[1], name


def test_foreign_keys_cascade_from_the_list_and_restrict_the_creator() -> None:
    (list_fk,) = TABLE.columns["list_id"].foreign_keys
    (creator_fk,) = TABLE.columns["creator_id"].foreign_keys
    assert (list_fk.target_fullname, list_fk.ondelete) == ("task_lists.id", "CASCADE")
    assert (creator_fk.target_fullname, creator_fk.ondelete) == ("users.id", "RESTRICT")


def test_constraint_and_index_names_match_the_reference_sql() -> None:
    names = {c.name for c in TABLE.constraints}
    assert {
        "tasks_pkey",
        "tasks_list_id_fkey",
        "tasks_creator_id_fkey",
        "ck_tasks_title",
        "ck_tasks_status",
        "ck_tasks_completed",
    } <= names
    assert {i.name for i in TABLE.indexes} == {"ix_tasks_list_status", "ix_tasks_creator"}


def test_updated_at_is_refreshed_on_orm_updates() -> None:
    assert TABLE.columns["updated_at"].onupdate is not None


# ---------- Comportamiento en PostgreSQL (nexora_test, esquema temporal)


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
def test_creator_with_tasks_cannot_be_deleted(model_session: Session) -> None:
    task_list = add_list(model_session)
    shared = TaskList(name="Equipo", list_type="shared", owner=task_list.owner)
    other = User(username="luis", email="luis@example.com", password_hash="hash")
    model_session.add_all([shared, other])
    model_session.flush()
    # La tarea está en una lista de otra persona: lo que bloquea es el creador.
    model_session.add(make_task(shared, creator=other))
    model_session.flush()

    with pytest.raises(IntegrityError, match="tasks_creator_id_fkey"):
        model_session.execute(delete(User).where(User.id == other.id))
