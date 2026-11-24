"""Rutas de invitaciones y participantes (RF-11, RF-12, RF-14). Delegan en services.invitations."""

from fastapi import APIRouter, Depends
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas.invitations import InvitationCreateIn, InvitationOut
from app.services import invitations

router = APIRouter(tags=["invitations"])


@router.post(
    "/lists/{list_id}/invitations",
    status_code=http_status.HTTP_201_CREATED,
    response_model=InvitationOut,
)
def invite(
    list_id: int,
    data: InvitationCreateIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Solo el propietario de una lista compartida; por correo o usuario."""
    return invitations.invite(db, user, list_id, data)


@router.get("/lists/{list_id}/invitations", response_model=list[InvitationOut])
def read_sent_invitations(
    list_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Pendientes de una lista (solo el propietario), para poder cancelarlas."""
    return invitations.sent_invitations(db, user, list_id)


@router.delete(
    "/lists/{list_id}/invitations/{invitation_id}", status_code=http_status.HTTP_204_NO_CONTENT
)
def cancel_invitation(
    list_id: int,
    invitation_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    invitations.cancel(db, user, list_id, invitation_id)


@router.delete("/lists/{list_id}/members/{user_id}", status_code=http_status.HTTP_204_NO_CONTENT)
def remove_member(
    list_id: int,
    user_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Expulsar: pierde el acceso y deja de ser responsable de las tareas de la lista."""
    invitations.remove_member(db, user, list_id, user_id)


@router.get("/invitations", response_model=list[InvitationOut])
def read_received_invitations(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Invitaciones pendientes que he recibido."""
    return invitations.received_invitations(db, user)


@router.post("/invitations/{invitation_id}/accept", response_model=InvitationOut)
def accept_invitation(
    invitation_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return invitations.accept(db, user, invitation_id)


@router.post("/invitations/{invitation_id}/reject", response_model=InvitationOut)
def reject_invitation(
    invitation_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return invitations.reject(db, user, invitation_id)
