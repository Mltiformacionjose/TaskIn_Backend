"""Rutas de listas: /lists (RF-08 a RF-10, RF-16, RF-17, RF-24). Delegan en services.lists."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas.lists import ListCreateIn, ListOut, ListPatch, ListSummaryOut, MemberOut
from app.services import lists
from app.services.access import get_list_for_member

router = APIRouter(prefix="/lists", tags=["lists"])


@router.get("", response_model=list[ListSummaryOut])
def read_lists(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Listas propias y compartidas conmigo, con su resumen."""
    return lists.list_summaries(db, user)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ListOut)
def create_list(
    data: ListCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return lists.create_list(db, user, data)


@router.get("/{list_id}", response_model=ListOut)
def read_list(list_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """404 si no existe o no eres miembro."""
    return get_list_for_member(db, list_id, user)


@router.patch("/{list_id}", response_model=ListOut)
def update_list(
    list_id: int,
    data: ListPatch,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Solo el propietario: nombre, descripción y pasar de personal a compartida (RF-16)."""
    return lists.update_list(db, user, list_id, data)


@router.delete("/{list_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_list(
    list_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> None:
    """Solo el propietario; «Mis tareas» no se elimina (409)."""
    lists.delete_list(db, user, list_id)


@router.get("/{list_id}/members", response_model=list[MemberOut])
def read_members(
    list_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return lists.members(db, get_list_for_member(db, list_id, user))
