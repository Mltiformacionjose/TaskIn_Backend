"""Invitaciones y participantes: invitar, aceptar, rechazar, cancelar, expulsar,
abandonar y transferir la propiedad.

Reglas (NEX-DOC-001 §4.5 y modelo v0.6, reglas 4 a 7):
- Solo el propietario invita y solo en listas compartidas (RN-04).
- Solo se invita a personas registradas, por correo o usuario (D-13); no a
  quien ya participa ni a quien tiene una invitación pendiente (D-24).
- La invitación pendiente no da acceso; no caduca. El invitado la acepta o
  la rechaza y el propietario la cancela (RN-05).
- Expulsar: la invitación pasa a «removed» y la persona deja de ser
  responsable de las tareas de esa lista; las tareas siguen (RN-08).
- Abandonar (RF-13): igual que la expulsión, pero lo hace la propia persona.
  El propietario no abandona su lista sin transferirla antes (RF-15).
- Transferir (RF-15): solo a un participante de una lista compartida. Esa
  persona pasa a ser la propietaria (su invitación queda como «removed») y
  el antiguo propietario sigue como participante con una invitación
  aceptada nueva. Las tareas y sus responsables no cambian.
- Al invitar se crea el aviso «invitation_received» si el invitado tiene
  los avisos activados.

Las invitaciones de una lista que está en la papelera (v0.8) no se ven ni
se responden: 404 hasta que se recupere.

Invitaciones que no son tuyas, o que no son de esa lista: 404. Invitación
tuya que ya no está pendiente: 409.
"""

from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.core.errors import ApiError
from app.models import Invitation, Task, TaskAssignee, TaskList, User
from app.schemas.invitations import InvitationCreateIn, InvitationOut
from app.services.access import get_list_for_member, require_owner
from app.services.activity import record
from app.services.notifications import notify


def invitation_not_found() -> ApiError:
    return ApiError(404, "not_found", "La invitación no existe o no es tuya.")


def _not_pending() -> ApiError:
    return ApiError(409, "invitation_not_pending", "Esta invitación ya no está pendiente.")


def _now() -> datetime:
    return datetime.now(timezone.utc)


_Owner = aliased(User)
_Invited = aliased(User)


def _query():
    return (
        select(Invitation, TaskList.name, _Owner.username, _Invited.username)
        .join(TaskList, Invitation.list_id == TaskList.id)
        .join(_Owner, TaskList.owner_id == _Owner.id)
        .join(_Invited, Invitation.invited_user_id == _Invited.id)
    )


def _row_out(row) -> InvitationOut:
    invitation, list_name, owner_username, invited_username = row
    return InvitationOut(
        id=invitation.id,
        list_id=invitation.list_id,
        list_name=list_name,
        owner_username=owner_username,
        invited_user_id=invitation.invited_user_id,
        invited_username=invited_username,
        status=invitation.status,
        created_at=invitation.created_at,
        responded_at=invitation.responded_at,
    )


def _out(db: Session, invitation_id: int) -> InvitationOut:
    return _row_out(db.execute(_query().where(Invitation.id == invitation_id)).one())


def _find_user(db: Session, identifier: str) -> User | None:
    column = User.email if "@" in identifier else User.username
    return db.scalar(select(User).where(func.lower(column) == identifier.lower()))


def _active_status(db: Session, list_id: int, user_id: int) -> str | None:
    return db.scalar(
        select(Invitation.status).where(
            Invitation.list_id == list_id,
            Invitation.invited_user_id == user_id,
            Invitation.status.in_(("pending", "accepted")),
        )
    )


def invite(db: Session, user: User, list_id: int, data: InvitationCreateIn) -> InvitationOut:
    task_list = get_list_for_member(db, list_id, user)
    require_owner(task_list, user, "invitar")
    if task_list.list_type == "personal":
        raise ApiError(409, "personal_list", "Las listas personales no admiten invitaciones.")

    invited = _find_user(db, data.identifier)
    if invited is None:
        raise ApiError(
            404, "user_not_found", "No hay ninguna cuenta con ese correo o usuario.", ["identifier"]
        )
    already_member = ApiError(
        409, "already_member", "Esa persona ya participa en la lista.", ["identifier"]
    )
    pending = ApiError(
        409, "invitation_pending", "Esa persona ya tiene una invitación pendiente.", ["identifier"]
    )
    if invited.id == task_list.owner_id:
        raise already_member
    status = _active_status(db, task_list.id, invited.id)
    if status == "accepted":
        raise already_member
    if status == "pending":
        raise pending

    invitation = Invitation(list_id=task_list.id, invited_user_id=invited.id, status="pending")
    db.add(invitation)
    try:
        db.flush()
    except IntegrityError as exc:  # dos invitaciones a la vez (uq_invitations_active)
        db.rollback()
        raise pending from exc
    notify(db, invited, "invitation_received", author=user, invitation_id=invitation.id)
    db.commit()
    return _out(db, invitation.id)


def sent_invitations(db: Session, user: User, list_id: int) -> list[InvitationOut]:
    """Invitaciones pendientes de una lista, para que el propietario las cancele."""
    task_list = get_list_for_member(db, list_id, user)
    require_owner(task_list, user, "ver sus invitaciones")
    rows = db.execute(
        _query()
        .where(Invitation.list_id == task_list.id, Invitation.status == "pending")
        .order_by(Invitation.created_at, Invitation.id)
    )
    return [_row_out(row) for row in rows]


def received_invitations(db: Session, user: User) -> list[InvitationOut]:
    """Invitaciones pendientes que he recibido, de la más reciente a la más antigua."""
    rows = db.execute(
        _query()
        .where(
            Invitation.invited_user_id == user.id,
            Invitation.status == "pending",
            TaskList.deleted_at.is_(None),  # una lista en la papelera no invita (v0.8)
        )
        .order_by(Invitation.created_at.desc(), Invitation.id.desc())
    )
    return [_row_out(row) for row in rows]


def _respond(db: Session, user: User, invitation_id: int, status: str) -> InvitationOut:
    invitation = db.get(Invitation, invitation_id)
    if invitation is None or invitation.invited_user_id != user.id:
        raise invitation_not_found()
    if db.get(TaskList, invitation.list_id).deleted_at is not None:
        raise invitation_not_found()  # la lista está en la papelera (v0.8)
    if invitation.status != "pending":
        raise _not_pending()
    invitation.status = status
    invitation.responded_at = _now()
    if status == "accepted":
        record(db, invitation.list_id, user, "member_joined", target_user_id=user.id)
    db.commit()
    return _out(db, invitation.id)


def accept(db: Session, user: User, invitation_id: int) -> InvitationOut:
    return _respond(db, user, invitation_id, "accepted")


def reject(db: Session, user: User, invitation_id: int) -> InvitationOut:
    return _respond(db, user, invitation_id, "rejected")


def cancel(db: Session, user: User, list_id: int, invitation_id: int) -> None:
    task_list = get_list_for_member(db, list_id, user)
    require_owner(task_list, user, "cancelar invitaciones")
    invitation = db.get(Invitation, invitation_id)
    if invitation is None or invitation.list_id != task_list.id:
        raise ApiError(404, "not_found", "La invitación no existe en esta lista.")
    if invitation.status != "pending":
        raise _not_pending()
    invitation.status = "cancelled"
    invitation.responded_at = _now()
    db.commit()


def remove_member(db: Session, user: User, list_id: int, member_id: int) -> None:
    task_list = get_list_for_member(db, list_id, user)
    require_owner(task_list, user, "expulsar participantes")
    if member_id == task_list.owner_id:
        raise ApiError(409, "cannot_remove_owner", "El propietario no puede expulsarse de su lista.")
    invitation = db.scalar(
        select(Invitation).where(
            Invitation.list_id == task_list.id,
            Invitation.invited_user_id == member_id,
            Invitation.status == "accepted",
        )
    )
    if invitation is None:
        raise _not_a_participant()
    _end_membership(db, invitation)
    record(db, task_list.id, user, "member_removed", target_user_id=member_id)
    db.commit()


def _not_a_participant() -> ApiError:
    return ApiError(404, "not_found", "Esa persona no participa en esta lista.")


def _accepted_invitation(db: Session, list_id: int, user_id: int) -> Invitation | None:
    return db.scalar(
        select(Invitation).where(
            Invitation.list_id == list_id,
            Invitation.invited_user_id == user_id,
            Invitation.status == "accepted",
        )
    )


def _end_membership(db: Session, invitation: Invitation) -> None:
    """La persona deja de participar y de ser responsable de las tareas de la lista."""
    invitation.status = "removed"
    db.execute(
        delete(TaskAssignee).where(
            TaskAssignee.user_id == invitation.invited_user_id,
            TaskAssignee.task_id.in_(select(Task.id).where(Task.list_id == invitation.list_id)),
        )
    )


def leave(db: Session, user: User, list_id: int) -> None:
    task_list = get_list_for_member(db, list_id, user)
    if task_list.owner_id == user.id:
        message = (
            "Tus listas personales no se abandonan; puedes eliminarlas."
            if task_list.list_type == "personal"
            else "Eres el propietario: transfiere la lista a otro participante antes de abandonarla."
        )
        raise ApiError(409, "owner_cannot_leave", message)
    _end_membership(db, _accepted_invitation(db, task_list.id, user.id))
    record(db, task_list.id, user, "member_left", target_user_id=user.id)
    db.commit()


def transfer(db: Session, user: User, list_id: int, new_owner_id: int) -> TaskList:
    task_list = get_list_for_member(db, list_id, user)
    require_owner(task_list, user, "transferirla")
    if task_list.list_type == "personal":
        raise ApiError(409, "personal_list", "Las listas personales no se transfieren.")
    if new_owner_id == user.id:
        raise ApiError(409, "already_owner", "Ya eres el propietario de esta lista.", ["user_id"])
    invitation = _accepted_invitation(db, task_list.id, new_owner_id)
    if invitation is None:
        raise _not_a_participant()

    # La nueva propietaria deja de ser invitada (sigue siendo miembro como
    # propietaria) y el antiguo propietario pasa a participante.
    invitation.status = "removed"
    db.flush()
    task_list.owner_id = new_owner_id
    db.add(
        Invitation(
            list_id=task_list.id, invited_user_id=user.id, status="accepted", responded_at=_now()
        )
    )
    record(db, task_list.id, user, "owner_changed", target_user_id=new_owner_id)
    db.commit()
    return task_list
