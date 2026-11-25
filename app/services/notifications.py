"""Avisos internos (RF-33, RF-36, ADR-0010).

En el MVP hay tres tipos (NEX-DOC-001 §7): tarea asignada, tarea vencida e
invitación recibida. Reglas (regla 10 del modelo v0.6):
- No se avisa al autor de su propia acción.
- Con el interruptor (`notifications_enabled`) apagado no se crean avisos.
- Se avisa a cada persona recién asignada, una vez por asignación.
- El aviso de vencimiento se crea al consultar (GET /notifications y
  GET /dashboard), uno por persona y tarea (uq_notifications_overdue). Es
  para los responsables; en una lista personal, para su propietario.
- Se consultan los avisos de los últimos 30 días, del más reciente al más
  antiguo.
- Papelera (v0.8): los avisos de tareas o listas en la papelera no se
  muestran (vuelven si se recuperan) y las tareas borradas no vencen.
"""

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import and_, exists, func, literal, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from app.core.errors import ApiError
from app.models import Invitation, Notification, Task, TaskAssignee, TaskList, User
from app.schemas.notifications import NotificationOut
from app.services.access import live_task_clause

HISTORY = timedelta(days=30)


def today() -> date:
    """Fecha de hoy en el servidor; la usan vencimientos y dashboard."""
    return date.today()


def notify(
    db: Session,
    recipient: User,
    notification_type: str,
    *,
    author: User | None = None,
    task_id: int | None = None,
    invitation_id: int | None = None,
) -> None:
    """Añade el aviso a la sesión (sin commit) si corresponde."""
    if author is not None and recipient.id == author.id:
        return
    if not recipient.notifications_enabled:
        return
    db.add(
        Notification(
            user_id=recipient.id,
            notification_type=notification_type,
            task_id=task_id,
            invitation_id=invitation_id,
        )
    )


def notify_assigned(db: Session, task_id: int, user_ids: set[int], author: User) -> list[User]:
    """Aviso «task_assigned» para las personas recién asignadas.

    Devuelve a quién hay que enviar además el correo de asignación (RF-34):
    las mismas personas que reciben el aviso, nunca el autor ni quien tiene
    los avisos desactivados (CA-24). El correo se envía tras el commit.
    """
    if not user_ids:
        return []
    recipients = [
        user
        for user in db.scalars(select(User).where(User.id.in_(user_ids)).order_by(User.id))
        if user.id != author.id and user.notifications_enabled
    ]
    for recipient in recipients:
        notify(db, recipient, "task_assigned", author=author, task_id=task_id)
    return recipients


def responsible_clause(user_id: int):
    """Condición SQL «user_id responde de Task»: responsable, o dueño de su
    lista personal. Nunca una tarea de la papelera."""
    assigned = exists().where(TaskAssignee.task_id == Task.id, TaskAssignee.user_id == user_id)
    own_list = aliased(TaskList)  # alias: no se correlaciona con un TaskList de fuera
    personal = exists().where(
        own_list.id == Task.list_id,
        own_list.list_type == "personal",
        own_list.owner_id == user_id,
    )
    return and_(live_task_clause(), or_(assigned, personal))


def create_overdue(db: Session, user: User, on: date | None = None) -> list[int]:
    """Crea (sin commit) los avisos de vencimiento que falten (ADR-0010).

    Devuelve los identificadores de las tareas que acaban de recibir aviso:
    el correo de vencimiento (RF-35) se envía solo por ellas.
    """
    if not user.notifications_enabled:
        return []
    overdue = select(literal(user.id), literal("task_overdue"), Task.id).where(
        Task.due_date < (on or today()),
        Task.status != "done",
        responsible_clause(user.id),
    )
    return list(
        db.scalars(
            insert(Notification)
            .from_select(["user_id", "notification_type", "task_id"], overdue)
            .on_conflict_do_nothing(
                index_elements=["user_id", "task_id"],
                index_where=text("notification_type = 'task_overdue'"),
            )
            .returning(Notification.task_id)
        )
    )


def _query():
    return (
        select(Notification, Task.title, TaskList.id, TaskList.name)
        .outerjoin(Task, Notification.task_id == Task.id)
        .outerjoin(Invitation, Notification.invitation_id == Invitation.id)
        .outerjoin(TaskList, TaskList.id == func.coalesce(Task.list_id, Invitation.list_id))
    )


def _row_out(row) -> NotificationOut:
    notification, task_title, list_id, list_name = row
    return NotificationOut(
        id=notification.id,
        notification_type=notification.notification_type,
        task_id=notification.task_id,
        task_title=task_title,
        invitation_id=notification.invitation_id,
        list_id=list_id,
        list_name=list_name,
        created_at=notification.created_at,
        read_at=notification.read_at,
    )


def list_notifications(db: Session, user: User) -> list[NotificationOut]:
    create_overdue(db, user)
    db.commit()
    since = datetime.now(timezone.utc) - HISTORY
    rows = db.execute(
        _query()
        .where(
            Notification.user_id == user.id,
            Notification.created_at >= since,
            or_(Task.id.is_(None), Task.deleted_at.is_(None)),
            or_(TaskList.id.is_(None), TaskList.deleted_at.is_(None)),
        )
        .order_by(Notification.created_at.desc(), Notification.id.desc())
    )
    return [_row_out(row) for row in rows]


def mark_read(db: Session, user: User, notification_id: int, read: bool) -> NotificationOut:
    notification = db.get(Notification, notification_id)
    if notification is None or notification.user_id != user.id:
        raise ApiError(404, "not_found", "El aviso no existe.")
    notification.read_at = datetime.now(timezone.utc) if read else None
    db.commit()
    return _row_out(db.execute(_query().where(Notification.id == notification.id)).one())
