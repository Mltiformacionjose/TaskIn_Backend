"""Esquemas de tareas (RF-19 a RF-24).

Límites del modelo v0.6: tasks.title varchar(150) no vacío; description es
text (la API la limita a 2000 caracteres). El título y la descripción se
recortan; una descripción vacía se guarda como NULL. due_date es una fecha
sin hora (AAAA-MM-DD).

En PATCH solo cambian los campos enviados: un campo ausente no se toca y
`description` o `due_date` a null los borran. `assignee_ids` sustituye a
todos los responsables. `expected_updated_at` (opcional) es el `updated_at`
que vio el formulario: si la tarea ha cambiado desde entonces, 409 (RF-29).
"""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, StringConstraints, field_validator

from app.core.ids import BodyId

TaskStatus = Literal["todo", "in_progress", "done"]
MyTasksScope = Literal["all", "created", "assigned"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Description = Annotated[str, StringConstraints(max_length=2000)]


def _blank_is_null(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


class TaskCreateIn(BaseModel):
    """El estado inicial lo fija el backend: «todo»."""

    title: Title
    description: Description | None = None
    due_date: date | None = None
    assignee_ids: list[BodyId] = []

    _description = field_validator("description", mode="after")(_blank_is_null)


class TaskPatch(BaseModel):
    title: Title | None = None
    description: Description | None = None
    due_date: date | None = None
    status: TaskStatus | None = None
    assignee_ids: list[BodyId] | None = None
    expected_updated_at: AwareDatetime | None = None

    _description = field_validator("description", mode="after")(_blank_is_null)

    @field_validator("title", "status", "assignee_ids", mode="before")
    @classmethod
    def _not_null(cls, value):
        """Estos campos se pueden omitir, pero no enviar a null."""
        if value is None:
            raise ValueError("no puede ser null")
        return value


class TaskOut(BaseModel):
    id: int
    list_id: int
    title: str
    description: str | None
    due_date: date | None
    status: TaskStatus
    creator_id: int | None  # null si quien la creó eliminó su cuenta (RF-07)
    assignee_ids: list[int]
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MyTaskOut(TaskOut):
    """Tarea de GET /me/tasks: añade el nombre de su lista."""

    list_name: str
