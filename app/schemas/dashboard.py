"""Esquemas del dashboard personal (RF-37, RF-38)."""

from datetime import date

from pydantic import BaseModel

from app.schemas.tasks import TaskStatus


class StatusCounts(BaseModel):
    todo: int
    in_progress: int
    done: int
    total: int


class DashboardTask(BaseModel):
    id: int
    list_id: int
    list_name: str
    title: str
    due_date: date
    status: TaskStatus


class DashboardOut(BaseModel):
    """`assigned`: mis tareas (asignadas a mí y las de mis listas personales).
    `created`: las que he creado en listas de las que soy miembro."""

    today: date
    assigned: StatusCounts
    created: StatusCounts
    upcoming: list[DashboardTask]
    overdue: list[DashboardTask]
