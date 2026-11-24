"""Esquemas de invitaciones (RF-11, RF-12, RF-14).

Se invita a una persona registrada por su correo o su nombre de usuario
(D-13): si el texto contiene «@» se busca por correo; si no, por usuario. En
los dos casos sin distinguir mayúsculas.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

InvitationStatus = Literal["pending", "accepted", "rejected", "cancelled", "removed"]


class InvitationCreateIn(BaseModel):
    identifier: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class InvitationOut(BaseModel):
    id: int
    list_id: int
    list_name: str
    owner_username: str
    invited_user_id: int
    invited_username: str
    status: InvitationStatus
    created_at: datetime
    responded_at: datetime | None
