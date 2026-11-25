"""Listas: crear, ver, listar con resumen, editar, borrar y ver miembros.

Reglas (modelo v0.6 y NEX-DOC-001):
- Solo los miembros ven una lista (regla 3); para el resto, 404.
- Quien crea una lista es su propietario; una lista nueva nunca es la lista
  por defecto (RF-08, RF-09).
- Solo el propietario borra la lista; «Mis tareas» no se borra (regla 2,
  RF-17). Borrar la lleva a la papelera (RF-18, v0.8): nadie la ve, salvo su
  propietario en la papelera, que la recupera con todo lo que tenía durante
  30 días. Después la tarea diaria (app.jobs.purge_trash) la borra de
  verdad, y la base borra en cascada tareas, responsables, invitaciones y
  avisos.
- El propietario decide si la lista exige fecha límite en sus tareas
  (RF-28, v0.8).
- Solo el propietario edita el nombre y la descripción. Una lista personal
  puede pasar a compartida (RF-16), pero no al revés, y «Mis tareas» sigue
  siendo personal.
"""

from datetime import datetime, timezone

from sqlalchemy import func, literal, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import Invitation, Task, TaskList, User
from app.schemas.lists import ListCreateIn, ListOut, ListPatch, ListSummaryOut, MemberOut
from app.services.access import get_list_for_member, member_clause, require_owner
from app.services.activity import record


def create_list(db: Session, user: User, data: ListCreateIn) -> TaskList:
    task_list = TaskList(
        name=data.name,
        description=data.description,
        list_type=data.list_type,
        owner_id=user.id,
        is_default=False,
        due_date_required=data.due_date_required,
    )
    db.add(task_list)
    db.commit()
    return task_list


def list_summaries(db: Session, user: User) -> list[ListSummaryOut]:
    """Listas de las que la persona es miembro, con sus recuentos (WF-002).

    Primero «Mis tareas»; después, de la más antigua a la más reciente.
    """
    task_count = (
        select(func.count())
        .where(Task.list_id == TaskList.id, Task.deleted_at.is_(None))
        .scalar_subquery()
    )
    done_count = (
        select(func.count())
        .where(Task.list_id == TaskList.id, Task.deleted_at.is_(None), Task.status == "done")
        .scalar_subquery()
    )
    accepted_count = (
        select(func.count())
        .where(Invitation.list_id == TaskList.id, Invitation.status == "accepted")
        .scalar_subquery()
    )
    rows = db.execute(
        select(
            TaskList,
            task_count.label("task_count"),
            done_count.label("done_count"),
            (literal(1) + accepted_count).label("member_count"),
        )
        .where(member_clause(user.id))
        .order_by(TaskList.is_default.desc(), TaskList.created_at, TaskList.id)
    ).all()
    return [
        ListSummaryOut(
            **ListOut.model_validate(row.TaskList).model_dump(),
            task_count=row.task_count,
            done_count=row.done_count,
            member_count=row.member_count,
        )
        for row in rows
    ]


def members(db: Session, task_list: TaskList) -> list[MemberOut]:
    """Propietario primero; después, quienes aceptaron, por orden de aceptación."""
    owner = db.get(User, task_list.owner_id)
    accepted = db.execute(
        select(User.id, User.username)
        .join(Invitation, Invitation.invited_user_id == User.id)
        .where(Invitation.list_id == task_list.id, Invitation.status == "accepted")
        .order_by(Invitation.responded_at, Invitation.id)
    ).all()
    return [MemberOut(user_id=owner.id, username=owner.username, is_owner=True)] + [
        MemberOut(user_id=row.id, username=row.username, is_owner=False) for row in accepted
    ]


def update_list(db: Session, user: User, list_id: int, data: ListPatch) -> TaskList:
    task_list = get_list_for_member(db, list_id, user)
    require_owner(task_list, user, "editarla")
    changes = data.model_dump(exclude_unset=True)

    new_type = changes.pop("list_type", task_list.list_type)
    if new_type != task_list.list_type:
        if task_list.is_default:
            raise ApiError(
                409, "default_list", "La lista «Mis tareas» siempre es personal.", ["list_type"]
            )
        if new_type == "personal":
            raise ApiError(
                409,
                "cannot_make_personal",
                "Una lista compartida no puede volver a ser personal.",
                ["list_type"],
            )

    edited = new_type != task_list.list_type
    task_list.list_type = new_type
    for field, value in changes.items():
        edited = edited or getattr(task_list, field) != value
        setattr(task_list, field, value)
    if edited:
        record(db, task_list.id, user, "list_updated")
    db.commit()
    return task_list


def delete_list(db: Session, user: User, list_id: int) -> None:
    task_list = get_list_for_member(db, list_id, user)
    require_owner(task_list, user, "eliminarla")
    if task_list.is_default:
        raise ApiError(409, "default_list", "La lista «Mis tareas» no se puede eliminar.")
    task_list.deleted_at = datetime.now(timezone.utc)
    record(db, task_list.id, user, "list_deleted")
    db.commit()


def restore_list(db: Session, user: User, list_id: int) -> TaskList:
    """Solo su propietario la saca de la papelera (RF-18); vuelve con todo."""
    task_list = db.scalar(
        select(TaskList).where(
            TaskList.id == list_id, TaskList.owner_id == user.id, TaskList.deleted_at.is_not(None)
        )
    )
    if task_list is None:
        raise ApiError(404, "not_found", "La lista no está en tu papelera.")
    task_list.deleted_at = None
    record(db, task_list.id, user, "list_restored")
    db.commit()
    return task_list
