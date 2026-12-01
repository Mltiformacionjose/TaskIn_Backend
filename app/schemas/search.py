"""Búsqueda de la paleta de comandos (Ctrl+K, 2026-12-01): listas y tareas por su nombre."""

from datetime import date

from pydantic import BaseModel

from app.schemas.lists import ListType
from app.schemas.tasks import TaskStatus


class SearchListOut(BaseModel):
    id: int
    name: str
    list_type: ListType
    is_default: bool


class SearchTaskOut(BaseModel):
    id: int
    list_id: int
    list_name: str
    title: str
    due_date: date | None
    status: TaskStatus


class SearchOut(BaseModel):
    lists: list[SearchListOut]
    tasks: list[SearchTaskOut]
