"""Rutas de avisos internos (RF-33). Delegan en services.notifications."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.ids import PathId
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas.notifications import NotificationOut, NotificationPatch
from app.services import notifications

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
def read_notifications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Últimos 30 días, del más reciente al más antiguo. Antes crea los avisos de vencimiento que falten."""
    return notifications.list_notifications(db, user)


@router.patch("/{notification_id}", response_model=NotificationOut)
def update_notification(
    notification_id: PathId,
    data: NotificationPatch,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return notifications.mark_read(db, user, notification_id, data.read)
