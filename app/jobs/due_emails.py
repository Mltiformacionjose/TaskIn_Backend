"""Correos de vencimiento (RF-35).

Uso: `python -m app.jobs.due_emails` (una vez al día, con cron o el
Programador de tareas de Windows).

Para cada persona con los avisos activados crea los avisos de vencimiento
que falten (los mismos de ADR-0010) y le envía un correo con las tareas que
acaban de recibir aviso. Como hay un solo aviso de vencimiento por persona
y tarea (uq_notifications_overdue), cada tarea vencida se avisa una sola
vez, aunque la tarea se ejecute varias veces. Si la persona abrió la app
antes y el aviso ya existía, no se le envía correo: ya lo ha visto.
"""

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.email import flush_emails
from app.models import Task, TaskList, User
from app.services.emails import send_overdue
from app.services.notifications import create_overdue, today

logger = logging.getLogger(__name__)


def run(db: Session, on: date | None = None) -> int:
    """Envía los correos pendientes y devuelve cuántos ha enviado."""
    on = on or today()
    sent = 0
    for user in db.scalars(select(User).where(User.notifications_enabled).order_by(User.id)):
        task_ids = create_overdue(db, user, on)
        db.commit()
        if not task_ids:
            continue
        rows = db.execute(
            select(Task, TaskList)
            .join(TaskList, Task.list_id == TaskList.id)
            .where(Task.id.in_(task_ids))
            .order_by(Task.due_date, Task.id)
        ).all()
        send_overdue(user, [(row.Task, row.TaskList) for row in rows])
        sent += 1
    return sent


def main() -> None:
    from app.db.session import SessionLocal

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    with SessionLocal() as db:
        sent = run(db)
    flush_emails()
    logger.info("Correos de vencimiento enviados: %d.", sent)


if __name__ == "__main__":
    main()
