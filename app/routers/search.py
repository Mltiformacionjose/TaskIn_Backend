"""Búsqueda: GET /search?q= (paleta de comandos Ctrl+K, 2026-12-01)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas.search import SearchOut
from app.services import search as search_service

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchOut)
def search(
    q: Annotated[str, Query(min_length=1, max_length=100)],
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Hasta 8 listas y 8 tareas cuyo nombre contiene `q`, solo de las listas de las que soy miembro."""
    return search_service.search(db, user, q)
