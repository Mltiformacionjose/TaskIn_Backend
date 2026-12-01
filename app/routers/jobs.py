"""Tareas programadas por HTTP: /jobs/* (despliegue en Vercel, 2026-11-30).

En local siguen siendo `python -m app.jobs.purge_trash` y
`python -m app.jobs.due_emails`. En Vercel no hay un proceso ni un cron del
sistema: sus *cron jobs* hacen un GET a estas rutas una vez al día
(backend/vercel.json) con la cabecera `Authorization: Bearer <CRON_SECRET>`.

Sin CRON_SECRET (local y pruebas por defecto) las rutas no existen: 404.
Con un secreto distinto: 401. No salen en /docs.
"""

import hmac
import logging

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.email import flush_emails
from app.core.errors import ApiError
from app.db.session import get_db
from app.jobs import due_emails
from app.services.trash import purge

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/jobs", tags=["jobs"], include_in_schema=False)


def require_cron_secret(authorization: str | None = Header(default=None)) -> None:
    """Solo el programador de Vercel conoce el secreto."""
    secret = settings.cron_secret.get_secret_value() if settings.cron_secret else ""
    if not secret:
        raise ApiError(404, "not_found", "El recurso no existe.")
    expected = f"Bearer {secret}"
    if not authorization or not hmac.compare_digest(authorization.encode(), expected.encode()):
        raise ApiError(401, "not_authenticated", "Falta el secreto de las tareas programadas.")


@router.get("/purge-trash", dependencies=[Depends(require_cron_secret)])
def purge_trash(db: Session = Depends(get_db)) -> dict[str, int]:
    """Borra lo que lleva más de 30 días en la papelera (RF-18)."""
    lists, tasks = purge(db)
    logger.info("Papelera vaciada: %d listas y %d tareas borradas.", lists, tasks)
    return {"lists": lists, "tasks": tasks}


@router.get("/due-emails", dependencies=[Depends(require_cron_secret)])
def send_due_emails(db: Session = Depends(get_db)) -> dict[str, int]:
    """Avisos y correos de tareas vencidas (RF-35)."""
    sent = due_emails.run(db)
    flush_emails()
    logger.info("Correos de vencimiento enviados: %d.", sent)
    return {"emails": sent}
