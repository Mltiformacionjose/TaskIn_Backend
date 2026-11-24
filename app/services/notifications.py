"""Avisos internos (RF-33, RF-36, ADR-0010).

En el MVP hay tres tipos: tarea asignada, tarea vencida e invitación
recibida (NEX-DOC-001 §7). Reglas (regla 10 del modelo v0.6):
- No se avisa al autor de su propia acción.
- Con el interruptor (`notifications_enabled`) apagado no se crean avisos.
"""

from sqlalchemy.orm import Session

from app.models import Notification, User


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
