"""Pruebas del modelo Activity (tabla activities, propuesta v0.7, migración 0003)."""

import pytest
from sqlalchemy import DateTime, String, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Activity, Task, TaskList, User

TABLE = Activity.__table__


@pytest.fixture
def setup(model_session: Session):
    ana = User(username="ana", email="ana@example.com", password_hash="hash")
    luis = User(username="luis", email="luis@example.com", password_hash="hash")
    model_session.add_all([ana, luis])
    model_session.flush()
    task_list = TaskList(name="Equipo", list_type="shared", owner_id=ana.id, is_default=False)
    model_session.add(task_list)
    model_session.flush()
    task = Task(list_id=task_list.id, title="Informe", creator_id=ana.id)
    model_session.add(task)
    model_session.flush()
    return ana, luis, task_list, task


# ---------- Estructura (sin base de datos)


def test_columns_and_nullability() -> None:
    expected = {
        "id": False,
        "list_id": False,
        "actor_id": False,
        "action": False,
        "task_id": True,
        "task_title": True,
        "target_user_id": True,
        "detail": True,
        "created_at": False,
    }
    assert {c.name: c.nullable for c in TABLE.columns} == expected
    assert list(TABLE.columns.keys()) == list(expected)
    assert isinstance(TABLE.columns["task_title"].type, String)
    assert TABLE.columns["task_title"].type.length == 150
    assert isinstance(TABLE.columns["created_at"].type, DateTime)
    assert TABLE.columns["created_at"].type.timezone is True


def test_foreign_keys_and_deletes() -> None:
    rules = {fk.parent.name: (fk.column.table.name, fk.ondelete) for fk in TABLE.foreign_keys}
    assert rules == {
        "list_id": ("task_lists", "CASCADE"),
        "actor_id": ("users", "CASCADE"),
        "task_id": ("tasks", "SET NULL"),
        "target_user_id": ("users", "CASCADE"),
    }


def test_constraint_and_index_names() -> None:
    names = {c.name for c in TABLE.constraints}
    assert {
        "activities_pkey",
        "ck_activities_action",
        "ck_activities_task",
        "ck_activities_target",
        "ck_activities_detail",
    } <= names
    assert {i.name for i in TABLE.indexes} == {"ix_activities_list", "ix_activities_task"}


# ---------- Comportamiento en PostgreSQL (taskin_test, esquema temporal)


@pytest.mark.integration
def test_valid_rows(setup, model_session: Session) -> None:
    ana, luis, task_list, task = setup
    rows = [
        Activity(list_id=task_list.id, actor_id=ana.id, action="task_created", task_id=task.id, task_title="Informe"),
        Activity(
            list_id=task_list.id,
            actor_id=ana.id,
            action="task_status_changed",
            task_id=task.id,
            task_title="Informe",
            detail="done",
        ),
        Activity(list_id=task_list.id, actor_id=luis.id, action="member_joined", target_user_id=luis.id),
        Activity(list_id=task_list.id, actor_id=ana.id, action="list_updated"),
    ]
    model_session.add_all(rows)
    model_session.flush()
    assert all(row.created_at is not None for row in rows)


@pytest.mark.integration
@pytest.mark.parametrize(
    ("fields", "constraint"),
    [
        ({"action": "otra"}, "ck_activities_action"),
        ({"action": "task_created"}, "ck_activities_task"),
        ({"action": "list_updated", "task_title": "x"}, "ck_activities_task"),
        ({"action": "member_left"}, "ck_activities_target"),
        ({"action": "task_status_changed", "task_title": "x"}, "ck_activities_detail"),
        ({"action": "task_status_changed", "task_title": "x", "detail": "hecha"}, "ck_activities_detail"),
        ({"action": "task_updated", "task_title": "x", "detail": "done"}, "ck_activities_detail"),
    ],
)
def test_checks(setup, model_session: Session, fields: dict, constraint: str) -> None:
    ana, _, task_list, _ = setup
    model_session.add(Activity(list_id=task_list.id, actor_id=ana.id, **fields))
    with pytest.raises(IntegrityError, match=constraint):
        model_session.flush()


@pytest.mark.integration
def test_deleting_the_task_keeps_the_entry_with_its_title(setup, model_session: Session) -> None:
    ana, _, task_list, task = setup
    entry = Activity(list_id=task_list.id, actor_id=ana.id, action="task_deleted", task_id=task.id, task_title="Informe")
    model_session.add(entry)
    model_session.flush()

    model_session.execute(delete(Task).where(Task.id == task.id))
    model_session.expire_all()
    kept = model_session.scalar(select(Activity).where(Activity.id == entry.id))
    assert (kept.task_id, kept.task_title) == (None, "Informe")


@pytest.mark.integration
def test_deleting_the_list_deletes_its_history(setup, model_session: Session) -> None:
    ana, _, task_list, _ = setup
    model_session.add(Activity(list_id=task_list.id, actor_id=ana.id, action="list_updated"))
    model_session.flush()

    model_session.execute(delete(TaskList).where(TaskList.id == task_list.id))
    assert model_session.scalars(select(Activity)).all() == []
