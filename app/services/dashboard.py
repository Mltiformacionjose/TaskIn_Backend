"""Dashboard personal (RF-37, RF-38; NEX-DOC-001 §9, D-21, D-24, RN-13).

- Mis tareas: las que tengo asignadas y todas las de mis listas personales
  (D-21). Sus totales por estado son `assigned`.
- `created`: tareas que he creado en listas de las que sigo siendo miembro.
- Próximas: sin hacer y con fecha entre hoy y dentro de la antelación de
  cada persona (2 días por defecto, RN-13; configurable, RF-27, v0.8).
- Vencidas: sin hacer y con fecha anterior a hoy. Sin fecha no cuentan.
- Sin periodo en el MVP (P-10). Al consultarlo se crean los avisos de
  vencimiento que falten (ADR-0010).
"""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Task, TaskList, User
from app.schemas.dashboard import DashboardOut, DashboardTask, StatusCounts
from app.services.notifications import create_overdue, responsible_clause, today
from app.services.tasks import scope_clause


def _counts(db: Session, condition) -> StatusCounts:
    rows = dict(
        db.execute(
            select(Task.status, func.count())
            .join(TaskList, Task.list_id == TaskList.id)
            .where(condition)
            .group_by(Task.status)
        ).all()
    )
    todo, in_progress, done = (rows.get(s, 0) for s in ("todo", "in_progress", "done"))
    return StatusCounts(todo=todo, in_progress=in_progress, done=done, total=todo + in_progress + done)


def _tasks(db: Session, *conditions) -> list[DashboardTask]:
    rows = db.execute(
        select(Task, TaskList.name)
        .join(TaskList, Task.list_id == TaskList.id)
        .where(*conditions)
        .order_by(Task.due_date, Task.id)
    )
    return [
        DashboardTask(
            id=task.id,
            list_id=task.list_id,
            list_name=list_name,
            title=task.title,
            due_date=task.due_date,
            status=task.status,
        )
        for task, list_name in rows
    ]


def dashboard(db: Session, user: User) -> DashboardOut:
    now = today()
    create_overdue(db, user, now)
    db.commit()

    mine = responsible_clause(user.id)
    pending = Task.status != "done"
    return DashboardOut(
        today=now,
        assigned=_counts(db, mine),
        created=_counts(db, scope_clause(user.id, "created")),
        upcoming=_tasks(
            db, mine, pending, Task.due_date >= now, Task.due_date <= now + timedelta(days=user.due_soon_days)
        ),
        overdue=_tasks(db, mine, pending, Task.due_date < now),
    )
