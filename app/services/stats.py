"""Estadísticas con periodo, lista y cumplimiento (RF-39).

Se calculan con las fechas que ya guarda cada tarea (`created_at`,
`completed_at`, `due_date`; RF-32): no hace falta ninguna tabla nueva. Los
instantes se pasan a la fecha local del servidor, la misma que usa `today()`
para los vencimientos.

- Periodo: de `start` a `end`, ambos incluidos. Por defecto, las últimas 8
  semanas hasta hoy. Como mucho 366 días.
- Alcance: el mismo que «Mis tareas» (P-34): `assigned`, `created` o `all`.
- Lista: opcional; tiene que ser una lista de la que soy miembro (si no, 404).
"""

from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import Task, TaskList, User
from app.schemas.dashboard import StatusCounts
from app.schemas.stats import ListStats, StatsOut, WeekStats
from app.schemas.tasks import MyTasksScope
from app.services.access import get_list_for_member
from app.services.notifications import today
from app.services.tasks import scope_clause

DEFAULT_DAYS = 55  # 8 semanas contando hoy
MAX_DAYS = 366


def _local_date(moment: datetime | None) -> date | None:
    return moment.astimezone().date() if moment else None


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def stats(
    db: Session,
    user: User,
    scope: MyTasksScope = "all",
    list_id: int | None = None,
    start: date | None = None,
    end: date | None = None,
) -> StatsOut:
    now = today()
    end = end or now
    start = start or end - timedelta(days=DEFAULT_DAYS)
    if start > end:
        raise ApiError(422, "invalid_period", "La fecha de inicio no puede ser posterior a la de fin.", ["start", "end"])
    if (end - start).days >= MAX_DAYS:
        raise ApiError(422, "invalid_period", "El periodo no puede superar un año.", ["start", "end"])

    conditions = [scope_clause(user.id, scope)]
    if list_id is not None:
        conditions.append(Task.list_id == get_list_for_member(db, list_id, user).id)
    rows = db.execute(
        select(Task, TaskList.name).join(TaskList, Task.list_id == TaskList.id).where(*conditions)
    ).all()

    weeks: dict[date, list[int]] = {}
    week = _monday(start)
    while week <= end:
        weeks[week] = [0, 0]
        week += timedelta(days=7)

    created = completed = on_time = late = 0
    status = {"todo": 0, "in_progress": 0, "done": 0}
    lists: dict[int, list] = defaultdict(lambda: ["", 0, 0])
    for task, list_name in rows:
        status[task.status] += 1
        entry = lists[task.list_id]
        entry[0] = list_name
        entry[1] += 1
        entry[2] += task.status == "done"

        created_on = _local_date(task.created_at)
        if start <= created_on <= end:
            created += 1
            weeks[_monday(created_on)][0] += 1
        completed_on = _local_date(task.completed_at)
        if completed_on and start <= completed_on <= end:
            completed += 1
            weeks[_monday(completed_on)][1] += 1
        if task.due_date and start <= task.due_date <= end:
            if completed_on and completed_on <= task.due_date:
                on_time += 1
            elif completed_on or task.due_date < now:
                late += 1

    return StatsOut(
        start=start,
        end=end,
        list_id=list_id,
        created=created,
        completed=completed,
        on_time=on_time,
        late=late,
        completion_rate=round(on_time / (on_time + late), 4) if on_time + late else None,
        status=StatusCounts(**status, total=sum(status.values())),
        weeks=[WeekStats(week_start=w, created=c, completed=d) for w, (c, d) in weeks.items()],
        by_list=sorted(
            (ListStats(list_id=i, list_name=n, total=t, done=d) for i, (n, t, d) in lists.items()),
            key=lambda item: (-item.total, item.list_name.lower(), item.list_id),
        ),
    )
