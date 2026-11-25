"""Historial de actividad de las listas (RF-31; propuesta v0.7, P-37).

Los servicios de tareas, listas e invitaciones llaman a `record` dentro de
su transacción, así una acción y su entrada del historial se confirman a la
vez. Se registra en todas las listas, también en las personales: así cada
cambio de estado de una tarea queda guardado con su autor y su hora (RN-16,
RF-32).

Lo ven los miembros de la lista, del más reciente al más antiguo. Si quien
hizo la acción eliminó su cuenta (RF-07, v0.8), la entrada sigue sin autor.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.models import Activity, Task, TaskList, User
from app.schemas.activity import ActivityOut
from app.services.access import get_list_for_member

DEFAULT_LIMIT = 50


def record(
    db: Session,
    list_id: int,
    actor: User,
    action: str,
    *,
    task: Task | None = None,
    target_user_id: int | None = None,
    detail: str | None = None,
) -> None:
    """Añade la entrada a la sesión (sin commit)."""
    db.add(
        Activity(
            list_id=list_id,
            actor_id=actor.id,
            action=action,
            task_id=task.id if task is not None else None,
            task_title=task.title if task is not None else None,
            target_user_id=target_user_id,
            detail=detail,
        )
    )


_Actor = aliased(User)
_Target = aliased(User)


def list_activity(
    db: Session,
    user: User,
    list_id: int,
    task_id: int | None = None,
    limit: int = DEFAULT_LIMIT,
) -> list[ActivityOut]:
    task_list: TaskList = get_list_for_member(db, list_id, user)
    query = (
        select(Activity, _Actor.username, _Target.username, Task.deleted_at)
        .outerjoin(_Actor, Activity.actor_id == _Actor.id)
        .outerjoin(_Target, Activity.target_user_id == _Target.id)
        .outerjoin(Task, Activity.task_id == Task.id)
        .where(Activity.list_id == task_list.id)
    )
    if task_id is not None:
        query = query.where(Activity.task_id == task_id)
    rows = db.execute(query.order_by(Activity.created_at.desc(), Activity.id.desc()).limit(limit))
    return [
        ActivityOut(
            id=entry.id,
            action=entry.action,
            actor_id=entry.actor_id,
            actor_username=actor,
            # Sin enlace a una tarea de la papelera: abrirla daría 404.
            task_id=entry.task_id if trashed_at is None else None,
            task_title=entry.task_title,
            target_user_id=entry.target_user_id,
            target_username=target,
            detail=entry.detail,
            created_at=entry.created_at,
        )
        for entry, actor, target, trashed_at in rows
    ]
