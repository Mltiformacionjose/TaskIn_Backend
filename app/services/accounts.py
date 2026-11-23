"""Cuentas de usuario: registro, acceso, ajustes y recuperación (RF-01 a RF-04).

Cada función es una operación completa y confirma su transacción.

- Registro: crea la persona y su lista personal por defecto «Mis tareas» en
  la misma transacción (regla 1 del modelo v0.6, P-26). No abre sesión.
- Acceso: error genérico si el correo o la contraseña fallan (CA-02).
- Recuperación (P-09): enlace de un solo uso que caduca a los 30 minutos;
  en la base solo queda su hash. Pedir otro sustituye al anterior. Mientras
  no haya proveedor de correo (AT-05, aplazada), el enlace se escribe en el
  registro del servidor. Cambiar la contraseña cierra todas las sesiones.
"""

import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ApiError
from app.core.security import hash_password, hash_session_token, verify_password
from app.models import TaskList, User, UserSession
from app.schemas.accounts import (
    LoginIn,
    PasswordResetConfirmIn,
    RegisterIn,
    SettingsPatch,
)
from app.services.sessions import create_session, revoke_all_sessions

logger = logging.getLogger(__name__)

DEFAULT_LIST_NAME = "Mis tareas"
RESET_DURATION = timedelta(minutes=30)
RESET_PATH = "/reset-password"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _username_taken() -> ApiError:
    return ApiError(409, "username_taken", "Ese nombre de usuario ya está en uso.", ["username"])


def _email_taken() -> ApiError:
    return ApiError(409, "email_taken", "Ya existe una cuenta con ese correo.", ["email"])


def _find_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email.lower()))


# ---------- Registro


def register(db: Session, data: RegisterIn) -> User:
    """Crea la cuenta y su lista «Mis tareas». 409 si el usuario o el correo existen."""
    if db.scalar(select(User.id).where(func.lower(User.username) == data.username.lower())):
        raise _username_taken()
    if _find_by_email(db, data.email):
        raise _email_taken()

    user = User(
        username=data.username,
        email=data.email,
        password_hash=hash_password(data.password),
    )
    db.add(user)
    db.add(TaskList(name=DEFAULT_LIST_NAME, list_type="personal", owner=user, is_default=True))
    try:
        db.commit()
    except IntegrityError as exc:
        # Dos registros a la vez con el mismo nombre o correo.
        db.rollback()
        constraint = str(exc.orig)
        if "uq_users_username" in constraint:
            raise _username_taken() from exc
        if "uq_users_email" in constraint:
            raise _email_taken() from exc
        raise
    return user


# ---------- Acceso


def login(db: Session, data: LoginIn) -> tuple[User, str]:
    """Comprueba las credenciales y abre una sesión. Devuelve la persona y el
    identificador para la cookie."""
    user = _find_by_email(db, data.email)
    # Se verifica siempre (con un hash de relleno si no hay cuenta) para que
    # el tiempo de respuesta no revele qué correos están registrados.
    password_ok = verify_password(data.password, user.password_hash if user else None)
    if user is None or not password_ok:
        raise ApiError(401, "invalid_credentials", "El correo o la contraseña no son correctos.")
    token, _ = create_session(db, user.id)
    db.commit()
    return user, token


def logout(db: Session, user_session: UserSession) -> None:
    """Cierra la sesión actual; las de otros dispositivos siguen abiertas."""
    user_session.revoked_at = _utc_now()
    db.commit()


# ---------- Ajustes


def update_settings(db: Session, user: User, data: SettingsPatch) -> User:
    user.notifications_enabled = data.notifications_enabled
    db.commit()
    return user


# ---------- Recuperación de contraseña


def request_password_reset(db: Session, email: str, now: datetime | None = None) -> None:
    """Prepara un enlace de recuperación si el correo existe.

    No devuelve nada ni indica si la cuenta existe: la respuesta HTTP es la
    misma en los dos casos.
    """
    user = _find_by_email(db, email)
    if user is None:
        return
    now = now or _utc_now()
    token = secrets.token_urlsafe(32)
    user.reset_token_hash = hash_session_token(token)
    user.reset_expires_at = now + RESET_DURATION
    db.commit()
    # AT-05 aplazada: sin proveedor de correo, el enlace va al registro.
    logger.info(
        "Enlace de recuperación para el usuario %s: %s%s?token=%s",
        user.id,
        settings.frontend_origin,
        RESET_PATH,
        token,
    )


def confirm_password_reset(
    db: Session, data: PasswordResetConfirmIn, now: datetime | None = None
) -> None:
    """Cambia la contraseña con un enlace válido y cierra todas las sesiones.

    El enlace deja de valer al usarse. Desconocido, ya usado o caducado dan
    el mismo error.
    """
    now = now or _utc_now()
    user = db.scalar(
        select(User).where(
            User.reset_token_hash == hash_session_token(data.token),
            User.reset_expires_at > now,
        )
    )
    if user is None:
        raise ApiError(
            400,
            "invalid_reset_token",
            "El enlace no es válido o ha caducado. Pide uno nuevo.",
            ["token"],
        )
    user.password_hash = hash_password(data.password)
    user.reset_token_hash = None
    user.reset_expires_at = None
    revoke_all_sessions(db, user.id, now)
    db.commit()
