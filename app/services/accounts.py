"""Cuentas de usuario: registro, acceso, ajustes, recuperación y baja (RF-01 a RF-07, RF-27).

Cada función es una operación completa y confirma su transacción.

- Registro: crea la persona y su lista personal por defecto «Mis tareas» en
  la misma transacción (regla 1 del modelo v0.6, P-26). No abre sesión.
- Acceso: error genérico si el correo o la contraseña fallan (CA-02).
- Perfil (RF-05): cambiar el nombre de usuario o el correo, que siguen
  siendo únicos sin distinguir mayúsculas. Cambiar el correo exige la
  contraseña actual, porque el correo es la vía para recuperar la cuenta.
- Contraseña (RF-05): con la contraseña actual; cierra las demás sesiones y
  anula cualquier enlace de recuperación pendiente. La sesión actual sigue.
- Verificación del correo (RF-06, P-37): al registrarse y al cambiar de
  correo se envía un enlace de un solo uso que caduca a las 24 horas (en la
  base, solo su hash). No bloquea el acceso: la app avisa mientras el
  correo no esté verificado y permite pedir otro enlace.
- Recuperación (P-09): enlace de un solo uso que caduca a los 30 minutos;
  en la base solo queda su hash. Pedir otro sustituye al anterior. El enlace
  se envía por correo (RF-34; con EMAIL_BACKEND=console, al registro del
  servidor). Cambiar la contraseña cierra todas las sesiones.
- Ajustes: avisos activados o no y, con la propuesta v0.8, la antelación de
  «próxima a vencer» (RF-27).
- Eliminar la cuenta (RF-07, v0.8): ver `delete_account`.
"""

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.security import hash_password, hash_session_token, verify_password
from app.models import Invitation, TaskList, User, UserSession
from app.schemas.accounts import (
    LoginIn,
    VerifyEmailIn,
    PasswordChangeIn,
    PasswordResetConfirmIn,
    ProfilePatch,
    RegisterIn,
    SettingsPatch,
)
from app.services.activity import record
from app.services.emails import send_email_verification, send_password_reset
from app.services.sessions import create_session, revoke_all_sessions


DEFAULT_LIST_NAME = "Mis tareas"
RESET_DURATION = timedelta(minutes=30)
VERIFY_DURATION = timedelta(hours=24)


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
    token = _issue_verification(user)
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
    _send_verification(user, token)
    return user


# ---------- Verificación del correo (RF-06)


def _issue_verification(user: User, now: datetime | None = None) -> str:
    """Prepara (sin commit) un enlace nuevo; sustituye al anterior."""
    token = secrets.token_urlsafe(32)
    user.verify_token_hash = hash_session_token(token)
    user.verify_expires_at = (now or _utc_now()) + VERIFY_DURATION
    return token


def _send_verification(user: User, token: str) -> None:
    send_email_verification(user, token, int(VERIFY_DURATION.total_seconds() // 3600))


def resend_verification(db: Session, user: User) -> None:
    """Envía otro enlace. 409 si el correo ya está verificado."""
    if user.email_verified:
        raise ApiError(409, "already_verified", "Tu correo ya está verificado.")
    token = _issue_verification(user)
    db.commit()
    _send_verification(user, token)


def verify_email(db: Session, data: VerifyEmailIn, now: datetime | None = None) -> None:
    """Marca el correo como verificado. Desconocido, usado o caducado: mismo error."""
    now = now or _utc_now()
    user = db.scalar(
        select(User).where(
            User.verify_token_hash == hash_session_token(data.token),
            User.verify_expires_at > now,
        )
    )
    if user is None:
        raise ApiError(
            400,
            "invalid_verify_token",
            "El enlace de verificación no es válido o ha caducado. Pide uno nuevo desde Ajustes.",
            ["token"],
        )
    user.email_verified_at = now
    user.verify_token_hash = None
    user.verify_expires_at = None
    db.commit()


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
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    db.commit()
    return user


# ---------- Eliminar la cuenta (RF-07, propuesta v0.8)


def delete_account(db: Session, user: User) -> None:
    """Borra la cuenta y lo que solo era suyo (NEX-DOC-001 §8).

    - 409 `owns_shared_lists` si es propietaria de listas compartidas (fuera
      de la papelera): antes hay que transferirlas o eliminarlas.
    - Se borran sus listas personales y lo que tenga en la papelera, con sus
      tareas; sus sesiones, invitaciones, avisos y asignaciones.
    - En las listas de otras personas deja de participar (queda «abandonó la
      lista» en el historial) y sus tareas siguen, con autor «usuario
      eliminado» (creator_id y actor_id a NULL, ON DELETE SET NULL).

    La contraseña actual la comprueba antes la ruta (límite de intentos).
    """
    shared = db.scalars(
        select(TaskList.name)
        .where(
            TaskList.owner_id == user.id,
            TaskList.list_type == "shared",
            TaskList.deleted_at.is_(None),
        )
        .order_by(TaskList.created_at, TaskList.id)
    ).all()
    if shared:
        names = ", ".join(f"«{name}»" for name in shared)
        raise ApiError(
            409,
            "owns_shared_lists",
            f"Antes de eliminar tu cuenta, transfiere o elimina tus listas compartidas: {names}.",
        )
    joined = db.scalars(
        select(Invitation.list_id)
        .join(TaskList, Invitation.list_id == TaskList.id)
        .where(
            Invitation.invited_user_id == user.id,
            Invitation.status == "accepted",
            TaskList.deleted_at.is_(None),
        )
    ).all()
    for list_id in joined:
        record(db, list_id, user, "member_left", target_user_id=user.id)
    db.flush()
    db.execute(delete(TaskList).where(TaskList.owner_id == user.id))
    db.execute(delete(User).where(User.id == user.id))
    db.commit()


# ---------- Perfil y contraseña (RF-05)


def _wrong_password() -> ApiError:
    return ApiError(
        400, "invalid_password", "La contraseña actual no es correcta.", ["current_password"]
    )


def check_current_password(user: User, password: str | None) -> None:
    """400 si falta la contraseña actual o no coincide."""
    if not password or not verify_password(password, user.password_hash):
        raise _wrong_password()


def email_changes(user: User, data: ProfilePatch) -> bool:
    return data.email is not None and data.email.lower() != user.email.lower()


def update_profile(db: Session, user: User, data: ProfilePatch) -> User:
    """Cambia el nombre de usuario o el correo. 409 si ya los usa otra cuenta.

    La contraseña actual (cuando hace falta) la comprueba la ruta antes,
    con `check_current_password`, para aplicar el límite de intentos.
    """
    if data.username is not None and data.username.lower() != user.username.lower():
        taken = db.scalar(
            select(User.id).where(
                func.lower(User.username) == data.username.lower(), User.id != user.id
            )
        )
        if taken:
            raise _username_taken()
    if email_changes(user, data):
        other = _find_by_email(db, data.email)
        if other is not None and other.id != user.id:
            raise _email_taken()
    token = None
    if email_changes(user, data):
        # El correo nuevo hay que verificarlo de nuevo (RF-06).
        user.email_verified_at = None
        token = _issue_verification(user)
    if data.username is not None:
        user.username = data.username
    if data.email is not None:
        user.email = data.email
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint = str(exc.orig)
        if "uq_users_username" in constraint:
            raise _username_taken() from exc
        if "uq_users_email" in constraint:
            raise _email_taken() from exc
        raise
    if token is not None:
        _send_verification(user, token)
    return user


def change_password(
    db: Session, user: User, current_session: UserSession, data: PasswordChangeIn
) -> None:
    """Nueva contraseña; las demás sesiones se cierran y la actual sigue.

    La contraseña actual la comprueba antes la ruta (límite de intentos).
    """
    user.password_hash = hash_password(data.new_password)
    user.reset_token_hash = None
    user.reset_expires_at = None
    revoke_all_sessions(db, user.id, keep_id=current_session.id)
    db.commit()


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
    # RF-34: se envía siempre, aunque los avisos estén desactivados (CA-24).
    # Con EMAIL_BACKEND=console el correo, con el enlace, sale en el registro.
    send_password_reset(user, token, int(RESET_DURATION.total_seconds() // 60))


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
