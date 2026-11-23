"""Esquemas de listas (RF-08 a RF-10, RF-17, RF-24).

Límites del modelo v0.6: task_lists.name varchar(150) no vacío y
description varchar(500). El nombre y la descripción se recortan; una
descripción vacía se guarda como NULL.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

ListType = Literal["personal", "shared"]


class ListCreateIn(BaseModel):
    """La lista nueva es de quien la crea y nunca es la lista por defecto."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
    description: Annotated[str, StringConstraints(max_length=500)] | None = None
    list_type: ListType

    @field_validator("description", mode="after")
    @classmethod
    def _blank_description_is_null(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class ListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    list_type: ListType
    owner_id: int
    is_default: bool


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
