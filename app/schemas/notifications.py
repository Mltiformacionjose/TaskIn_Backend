"""Esquemas de avisos internos (RF-33).

Cada aviso trae lo necesario para mostrarlo sin más peticiones: el título de
la tarea (en los de tarea) y la lista a la que pertenece la tarea o la
invitación.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

NotificationType = Literal["task_assigned", "task_overdue", "invitation_received"]


class NotificationOut(BaseModel):
    id: int
    notification_type: NotificationType
    task_id: int | None
    task_title: str | None
    invitation_id: int | None
    list_id: int | None
    list_name: str | None
    created_at: datetime
    read_at: datetime | None


class NotificationPatch(BaseModel):
    """true marca el aviso como leído; false, como no leído."""

    read: bool
