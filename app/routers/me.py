"""Rutas de la persona que ha iniciado sesión: /me (RF-02, RF-04, RF-36)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas.accounts import SettingsOut, SettingsPatch, UserOut
from app.services import accounts

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=UserOut)
def read_me(user: User = Depends(get_current_user)):
    return user


@router.get("/settings", response_model=SettingsOut)
def read_settings(user: User = Depends(get_current_user)):
    return user


@router.patch("/settings", response_model=SettingsOut)
def update_settings(
    data: SettingsPatch,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Activa o desactiva los avisos internos."""
    return accounts.update_settings(db, user, data)
