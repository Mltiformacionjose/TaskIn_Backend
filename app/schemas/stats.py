"""Estadísticas del dashboard con periodo y lista (RF-39)."""

from datetime import date

from pydantic import BaseModel

from app.schemas.dashboard import StatusCounts


class WeekStats(BaseModel):
    """Semana de lunes a domingo; solo cuenta los días dentro del periodo."""

    week_start: date
    created: int
    completed: int


class ListStats(BaseModel):
    list_id: int
    list_name: str
    total: int
    done: int


class StatsOut(BaseModel):
    """`created` y `completed`: tareas creadas y completadas en el periodo.

    Cumplimiento: de las tareas con fecha límite dentro del periodo que ya
    han vencido o se han completado, `on_time` se completaron a tiempo y
    `late` tarde o siguen sin hacer. `completion_rate` = on_time / (on_time
    + late), o null si no hay ninguna. `status` y `by_list` son el estado
    actual de las tareas del alcance (y de la lista, si se filtra).
    """

    start: date
    end: date
    list_id: int | None
    created: int
    completed: int
    on_time: int
    late: int
    completion_rate: float | None
    status: StatusCounts
    weeks: list[WeekStats]
    by_list: list[ListStats]
