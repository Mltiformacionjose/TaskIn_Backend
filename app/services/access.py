"""Quién puede ver y cambiar cada lista (regla 3 del modelo v0.6).

Miembros de una lista = su propietario + las personas con la invitación
aceptada. Quien no es miembro recibe 404, como si la lista no existiera
(no se revela su existencia). Un miembro que intenta algo reservado al
propietario recibe 403.

Lo usan los servicios de listas, tareas e invitaciones.
"""

from sqlalchemy import ColumnElement, exists, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import Invitation, TaskList, User


def list_not_found() -> ApiError:
    return ApiError(404, "not_found", "La lista no existe o no tienes acceso a ella.")


def accepted_member_clause(user_id: int) -> ColumnElement[bool]:
    """Condición SQL «user_id tiene la invitación aceptada en TaskList.id»."""
    return exists().where(
        Invitation.list_id == TaskList.id,
        Invitation.invited_user_id == user_id,
        Invitation.status == "accepted",
    )


def member_clause(user_id: int) -> ColumnElement[bool]:
    """Condición SQL «user_id es miembro de TaskList» (propietario o aceptado)."""
    return or_(TaskList.owner_id == user_id, accepted_member_clause(user_id))


def get_list_for_member(db: Session, list_id: int, user: User) -> TaskList:
    """La lista si la persona es miembro; si no, 404."""
    task_list = db.scalar(select(TaskList).where(TaskList.id == list_id, member_clause(user.id)))
    if task_list is None:
        raise list_not_found()
    return task_list


def require_owner(task_list: TaskList, user: User, action: str) -> None:
    """403 si la persona es miembro pero no propietaria de la lista."""
    if task_list.owner_id != user.id:
        raise ApiError(403, "not_owner", f"Solo el propietario de la lista puede {action}.")
