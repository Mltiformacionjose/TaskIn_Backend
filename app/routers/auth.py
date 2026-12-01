"""Rutas de acceso: /auth/* (RF-01 a RF-03). Delegan en services.accounts."""

import time

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.config import settings
from app.core.errors import ApiError
from app.db.session import get_db
from app.dependencies.auth import clear_session_cookie, get_current_session, set_session_cookie
from app.models import UserSession
from app.schemas.accounts import (
    LoginIn,
    PasswordResetConfirmIn,
    PasswordResetRequestIn,
    RegisterIn,
    UserOut,
    VerifyEmailIn,
)
from app.services import accounts

router = APIRouter(prefix="/auth", tags=["auth"])

# «¿Has olvidado tu contraseña?» tarda siempre al menos esto (2026-12-01). Si existe la cuenta se
# envía el correo antes de responder (EMAIL_SEND_MODE=inline, Vercel) y tarda ~1 s más: sin este
# mínimo, el tiempo de respuesta revelaría qué correos están registrados.
RESET_MIN_SECONDS = 2.5


def _wait_until(started: float, seconds: float) -> None:
    remaining = seconds - (time.monotonic() - started)
    if remaining > 0:
        time.sleep(remaining)


def _client_ip(request: Request) -> str | None:
    """IP del cliente: la de CLIENT_IP_HEADER si se configuró (proxy), o la de la conexión."""
    if settings.client_ip_header:
        forwarded = request.headers.get(settings.client_ip_header, "")
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else None


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=UserOut)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    """Crea la cuenta y su lista «Mis tareas». No inicia sesión."""
    return accounts.register(db, data)


@router.post("/login", response_model=UserOut)
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Inicia sesión y envía la cookie taskin_session. 429 tras 10 fallos en 15 minutos."""
    ip_key, email_key = rate_limit.keys(_client_ip(request), data.email)
    rate_limit.check(rate_limit.login_limiter, ip_key, email_key)
    try:
        user, token = accounts.login(db, data)
    except ApiError:
        rate_limit.login_limiter.hit(ip_key)
        rate_limit.login_limiter.hit(email_key)
        raise
    rate_limit.login_limiter.reset(email_key)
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
def request_password_reset(
    data: PasswordResetRequestIn, request: Request, db: Session = Depends(get_db)
) -> None:
    """Responde siempre igual y en el mismo tiempo, exista o no la cuenta. 429 tras 5 solicitudes en una hora."""
    started = time.monotonic()
    limit_keys = rate_limit.keys(_client_ip(request), data.email)
    rate_limit.check(rate_limit.reset_limiter, *limit_keys)
    for key in limit_keys:
        rate_limit.reset_limiter.hit(key)
    accounts.request_password_reset(db, data.email)
    _wait_until(started, RESET_MIN_SECONDS)


@router.post("/verify-email", status_code=status.HTTP_204_NO_CONTENT)
def verify_email(data: VerifyEmailIn, db: Session = Depends(get_db)) -> None:
    """Confirma el correo con el enlace recibido (RF-06). No hace falta sesión."""
    accounts.verify_email(db, data)


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
def confirm_password_reset(data: PasswordResetConfirmIn, db: Session = Depends(get_db)) -> None:
    """Nueva contraseña con el enlace recibido; cierra todas las sesiones."""
    accounts.confirm_password_reset(db, data)
