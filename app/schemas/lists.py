"""Esquemas de listas (RF-08 a RF-10, RF-13, RF-15 a RF-18, RF-24, RF-28).

Límites del modelo v0.6: task_lists.name varchar(150) no vacío y
description varchar(500). El nombre y la descripción se recortan; una
descripción vacía se guarda como NULL. `due_date_required` (RF-28,
propuesta v0.8): las tareas de la lista tienen que llevar fecha límite.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from app.core.ids import BodyId

ListType = Literal["personal", "shared"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Description = Annotated[str, StringConstraints(max_length=500)]


def _blank_is_null(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


class ListCreateIn(BaseModel):
    """La lista nueva es de quien la crea y nunca es la lista por defecto."""

    name: Name
    description: Description | None = None
    list_type: ListType
    due_date_required: bool = False

    _description = field_validator("description", mode="after")(_blank_is_null)


class ListPatch(BaseModel):
    """Editar una lista (solo el propietario). Solo cambian los campos enviados.

    `list_type` solo admite pasar de «personal» a «shared» (RF-16).
    """

    name: Name | None = None
    description: Description | None = None
    list_type: ListType | None = None
    due_date_required: bool | None = None

    _description = field_validator("description", mode="after")(_blank_is_null)

    @field_validator("name", "list_type", "due_date_required", mode="before")
    @classmethod
    def _not_null(cls, value):
        """Estos campos se pueden omitir, pero no enviar a null."""
        if value is None:
            raise ValueError("no puede ser null")
        return value


class TransferIn(BaseModel):
    """Nueva persona propietaria: un participante de la lista (RF-15)."""

    user_id: BodyId


class ListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    list_type: ListType
    owner_id: int
    is_default: bool
    due_date_required: bool


class ListSummaryOut(ListOut):
    """Lista con el resumen de WF-002 Mis listas."""

    task_count: int
    done_count: int
    member_count: int


class MemberOut(BaseModel):
    """Participante de una lista; incluye al propietario."""

    user_id: int
    username: str
    is_owner: bool
