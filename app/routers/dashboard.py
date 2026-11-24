"""Ruta del dashboard personal (RF-37, RF-38). Delega en services.dashboard."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas.dashboard import DashboardOut
from app.services import dashboard

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardOut)
def read_dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Totales por estado, creadas, próximas (2 días) y vencidas. Sin periodo."""
    return dashboard.dashboard(db, user)
