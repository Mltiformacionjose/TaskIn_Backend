"""Rutas de listas: /lists (RF-08 a RF-10, RF-16 a RF-18, RF-24, RF-28, RF-31). Delegan en services.lists y services.activity."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.ids import PathId, QueryId
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas.activity import ActivityOut
from app.schemas.lists import ListCreateIn, ListOut, ListPatch, ListSummaryOut, MemberOut
from app.services import activity, lists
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
def read_list(list_id: PathId, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """404 si no existe o no eres miembro."""
    return get_list_for_member(db, list_id, user)


@router.patch("/{list_id}", response_model=ListOut)
def update_list(
    list_id: PathId,
    data: ListPatch,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Solo el propietario: nombre, descripción y pasar de personal a compartida (RF-16)."""
    return lists.update_list(db, user, list_id, data)


@router.delete("/{list_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_list(
    list_id: PathId, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> None:
    """Solo el propietario; la lleva a la papelera 30 días (RF-18). «Mis tareas» no se elimina (409)."""
    lists.delete_list(db, user, list_id)


@router.post("/{list_id}/restore", response_model=ListOut)
def restore_list(
    list_id: PathId, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Solo su propietario la saca de la papelera, con todas sus tareas (RF-18)."""
    return lists.restore_list(db, user, list_id)


@router.get("/{list_id}/members", response_model=list[MemberOut])
def read_members(
    list_id: PathId, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return lists.members(db, get_list_for_member(db, list_id, user))


@router.get("/{list_id}/activity", response_model=list[ActivityOut])
def read_activity(
    list_id: PathId,
    task_id: QueryId | None = None,
    limit: int = Query(activity.DEFAULT_LIMIT, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Historial de la lista, del más reciente al más antiguo (RF-31).

    Con `task_id`, solo el de esa tarea (p. ej. sus cambios de estado, RF-32).
    """
    return activity.list_activity(db, user, list_id, task_id, limit)
