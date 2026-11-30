"""Rutas del dashboard personal (RF-37 a RF-39). Delegan en services.dashboard y services.stats."""

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.ids import QueryId
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas.dashboard import DashboardOut
from app.schemas.stats import StatsOut
from app.schemas.tasks import MyTasksScope
from app.services import dashboard, stats

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardOut)
def read_dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Totales por estado, creadas, próximas (2 días) y vencidas. Sin periodo."""
    return dashboard.dashboard(db, user)


@router.get("/stats", response_model=StatsOut)
def read_stats(
    scope: MyTasksScope = "all",
    list_id: QueryId | None = None,
    start: date | None = None,
    end: date | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Creadas y completadas por semana, cumplimiento y estado por lista (RF-39).

    Por defecto, las últimas 8 semanas; como mucho un año.
    """
    return stats.stats(db, user, scope, list_id, start, end)
