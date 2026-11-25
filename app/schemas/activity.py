"""Historial de actividad de una lista (RF-31)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

ActivityAction = Literal[
    "task_created",
    "task_updated",
    "task_status_changed",
    "task_deleted",
    "task_restored",
    "member_joined",
    "member_left",
    "member_removed",
    "owner_changed",
    "list_updated",
    "list_deleted",
    "list_restored",
]


class ActivityOut(BaseModel):
    """Una entrada. `task_title` es la copia guardada al registrarla (la tarea
    puede haberse borrado o estar en la papelera: `task_id` es null).
    `detail` es el estado nuevo en `task_status_changed`. `target_*` es la
    persona afectada en las acciones de participantes. `actor_*` y `target_*`
    son null si esa persona eliminó su cuenta (RF-07, v0.8)."""

    id: int
    action: ActivityAction
    actor_id: int | None
    actor_username: str | None
    task_id: int | None
    task_title: str | None
    target_user_id: int | None
    target_username: str | None
    detail: str | None
    created_at: datetime
