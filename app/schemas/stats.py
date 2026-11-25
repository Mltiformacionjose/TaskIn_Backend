"""Estadísticas del dashboard con periodo y lista (RF-39) y evolución (RF-40)."""

from datetime import date

from pydantic import BaseModel

from app.schemas.dashboard import StatusCounts


class WeekStats(BaseModel):
    """Semana de lunes a domingo; solo cuenta los días dentro del periodo.

    Evolución (RF-40): `open` son las tareas del alcance pendientes al acabar
    la semana (o el periodo) y `actions` las entradas del historial de mis
    listas en esa semana.
    """

    week_start: date
    created: int
    completed: int
    open: int
    actions: int


class ContributorStats(BaseModel):
    """Actividad de una persona en el periodo (RF-40). `user_id` y `username`
    son null para las cuentas eliminadas. `completed`: tareas que pasó a «Hecha»."""

    user_id: int | None
    username: str | None
    actions: int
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
    `contributors` (RF-40): quién ha hecho cosas en mis listas (o en la
    lista filtrada) en el periodo, de más a menos acciones.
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
    contributors: list[ContributorStats]
