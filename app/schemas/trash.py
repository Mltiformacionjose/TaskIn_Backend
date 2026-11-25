"""Papelera de listas y tareas (RF-18, RF-30; propuesta v0.8, P-40)."""

from datetime import datetime

from pydantic import BaseModel

from app.schemas.lists import ListType


class TrashListOut(BaseModel):
    """Lista mía en la papelera. `task_count`: las tareas que volverán con ella."""

    id: int
    name: str
    list_type: ListType
    task_count: int
    deleted_at: datetime
    purge_at: datetime


class TrashTaskOut(BaseModel):
    """Tarea en la papelera de una lista de la que soy miembro.
    `deleted_by_*` es null si esa persona eliminó su cuenta."""

    id: int
    title: str
    list_id: int
    list_name: str
    deleted_at: datetime
    purge_at: datetime
    deleted_by_id: int | None
    deleted_by_username: str | None


class TrashOut(BaseModel):
    """Lo más reciente primero. `retention_days`: días hasta el borrado definitivo."""

    retention_days: int
    lists: list[TrashListOut]
    tasks: list[TrashTaskOut]
