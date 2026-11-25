"""Historial de actividad de una lista (RF-31)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

ActivityAction = Literal[
    "task_created",
    "task_updated",
    "task_status_changed",
    "task_deleted",
    "member_joined",
    "member_left",
    "member_removed",
    "owner_changed",
    "list_updated",
]


class ActivityOut(BaseModel):
    """Una entrada. `task_title` es la copia guardada al registrarla (la tarea
    puede haberse borrado: `task_id` es null). `detail` es el estado nuevo en
    `task_status_changed`. `target_*` es la persona afectada en las acciones
    de participantes."""

    id: int
    action: ActivityAction
    actor_id: int
    actor_username: str
    task_id: int | None
    task_title: str | None
    target_user_id: int | None
    target_username: str | None
    detail: str | None
    created_at: datetime
