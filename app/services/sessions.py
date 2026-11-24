"""Sesiones de usuario guardadas en PostgreSQL (ADR-0008).

Estas funciones hacen flush pero no commit: las usan los servicios de
inicio de sesión, cierre de sesión y cambio de contraseña, que confirman la
transacción junto con el resto de su operación.

Una sesión es válida si existe, no está revocada y no ha caducado. La
caducidad es fija (7 días desde el inicio de sesión): usar la aplicación no
la alarga.
"""

from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.security import (
    SESSION_DURATION,
    generate_session_token,
    hash_session_token,
)
from app.models import UserSession


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def create_session(
    db: Session, user_id: int, now: datetime | None = None
) -> tuple[str, UserSession]:
    """Abre una sesión y devuelve el identificador para la cookie y la fila.

    El identificador original solo existe en la respuesta; en la base queda
    su hash.
    """
    now = now or _utc_now()
    token = generate_session_token()
    user_session = UserSession(
        user_id=user_id,
        token_hash=hash_session_token(token),
        created_at=now,
        expires_at=now + SESSION_DURATION,
    )
    db.add(user_session)
    db.flush()
    return token, user_session


def get_active_session(
    db: Session, token: str | None, now: datetime | None = None
) -> UserSession | None:
    """Devuelve la sesión del identificador si es válida; si no, None.

    Ausente, desconocida, revocada o caducada dan el mismo resultado, para
    que la respuesta 401 sea idéntica en todos los casos.
    """
    if not token:
        return None
    now = now or _utc_now()
    return db.scalar(
        select(UserSession).where(
            UserSession.token_hash == hash_session_token(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
    )


def revoke_session(db: Session, token: str | None, now: datetime | None = None) -> bool:
    """Revoca la sesión del identificador (cerrar sesión). True si había una abierta."""
    user_session = get_active_session(db, token, now)
    if user_session is None:
        return False
    user_session.revoked_at = now or _utc_now()
    db.flush()
    return True


def revoke_all_sessions(
    db: Session, user_id: int, now: datetime | None = None, keep_id: int | None = None
) -> int:
    """Revoca todas las sesiones abiertas de la persona (cambio o recuperación
    de contraseña), salvo `keep_id` si se indica. Devuelve cuántas se han
    revocado."""
    statement = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if keep_id is not None:
        statement = statement.where(UserSession.id != keep_id)
    result = db.execute(
        statement.values(revoked_at=now or _utc_now())
        .execution_options(synchronize_session="fetch")
    )
    db.flush()
    return result.rowcount
