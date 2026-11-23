"""Rutas de acceso: /auth/* (RF-01 a RF-03). Delegan en services.accounts."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import clear_session_cookie, get_current_session, set_session_cookie
from app.models import UserSession
from app.schemas.accounts import (
    LoginIn,
    PasswordResetConfirmIn,
    PasswordResetRequestIn,
    RegisterIn,
    UserOut,
)
from app.services import accounts

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=UserOut)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    """Crea la cuenta y su lista «Mis tareas». No inicia sesión."""
    return accounts.register(db, data)


@router.post("/login", response_model=UserOut)
def login(data: LoginIn, response: Response, db: Session = Depends(get_db)):
    """Inicia sesión y envía la cookie taskin_session."""
    user, token = accounts.login(db, data)
    set_session_cookie(response, token)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    user_session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> None:
    """Cierra la sesión actual y borra la cookie."""
    accounts.logout(db, user_session)
    clear_session_cookie(response)


@router.post("/password-reset/request", status_code=status.HTTP_204_NO_CONTENT)
def request_password_reset(data: PasswordResetRequestIn, db: Session = Depends(get_db)) -> None:
    """Responde siempre igual, exista o no la cuenta."""
    accounts.request_password_reset(db, data.email)


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
def confirm_password_reset(data: PasswordResetConfirmIn, db: Session = Depends(get_db)) -> None:
    """Nueva contraseña con el enlace recibido; cierra todas las sesiones."""
    accounts.confirm_password_reset(db, data)
