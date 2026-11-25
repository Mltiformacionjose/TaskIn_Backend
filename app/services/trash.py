"""Papelera de listas y tareas (RF-18, RF-30; propuesta v0.8, P-40).

- Listas: cada propietario ve las suyas (NEX-DOC-001 §4: solo él las
  recupera). Con la lista vuelven todas sus tareas, participantes y avisos.
- Tareas: cualquier miembro de una lista ve y recupera las tareas borradas de
  esa lista (§5.7). Las tareas de una lista que está en la papelera no salen
  aquí: solo vuelven con la lista.
- A los 30 días (RETENTION) `purge` lo borra de verdad. La ejecuta la tarea
  diaria `python -m app.jobs.purge_trash`.

Recuperar está en services.lists.restore_list y services.tasks.restore_task.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import Task, TaskList, User
from app.schemas.trash import TrashListOut, TrashOut, TrashTaskOut
from app.services.access import member_clause

RETENTION = timedelta(days=30)


def trash(db: Session, user: User) -> TrashOut:
    task_count = (
        select(func.count()).where(Task.list_id == TaskList.id, Task.deleted_at.is_(None)).scalar_subquery()
    )
    lists = db.execute(
        select(TaskList, task_count)
        .where(TaskList.owner_id == user.id, TaskList.deleted_at.is_not(None))
        .order_by(TaskList.deleted_at.desc(), TaskList.id.desc())
    ).all()
    tasks = db.execute(
        select(Task, TaskList.name, User.username)
        .join(TaskList, Task.list_id == TaskList.id)
        .outerjoin(User, Task.deleted_by_id == User.id)
        .where(Task.deleted_at.is_not(None), member_clause(user.id))
        .order_by(Task.deleted_at.desc(), Task.id.desc())
    ).all()
    return TrashOut(
        retention_days=RETENTION.days,
        lists=[
            TrashListOut(
                id=task_list.id,
                name=task_list.name,
                list_type=task_list.list_type,
                task_count=count,
                deleted_at=task_list.deleted_at,
                purge_at=task_list.deleted_at + RETENTION,
            )
            for task_list, count in lists
        ],
        tasks=[
            TrashTaskOut(
                id=task.id,
                title=task.title,
                list_id=task.list_id,
                list_name=list_name,
                deleted_at=task.deleted_at,
                purge_at=task.deleted_at + RETENTION,
                deleted_by_id=task.deleted_by_id,
                deleted_by_username=username,
            )
            for task, list_name, username in tasks
        ],
    )


def purge(db: Session, now: datetime | None = None) -> tuple[int, int]:
    """Borra de verdad lo que lleva más de 30 días en la papelera.

    Devuelve (listas, tareas) borradas. Las tareas de esas listas se borran
    en cascada y no se cuentan aparte.
    """
    limit = (now or datetime.now(timezone.utc)) - RETENTION
    lists = db.execute(delete(TaskList).where(TaskList.deleted_at <= limit)).rowcount
    tasks = db.execute(delete(Task).where(Task.deleted_at <= limit)).rowcount
    db.commit()
    return lists, tasks
