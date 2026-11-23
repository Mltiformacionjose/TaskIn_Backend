"""Usuario autenticado y cookie de sesión (ADR-0008, AT-04).

La cookie taskin_session es HttpOnly, SameSite=Lax, Path=/, sin Domain y
dura 7 días. Secure depende de COOKIE_SECURE (true en producción).
"""

from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ApiError
from app.core.security import SESSION_COOKIE_NAME, SESSION_DURATION
from app.db.session import get_db
from app.models import User, UserSession
from app.services.sessions import get_active_session


def not_authenticated() -> ApiError:
    return ApiError(401, "not_authenticated", "Inicia sesión para continuar.")


def set_session_cookie(response: Response, token: str) -> None:
    """Envía al navegador el identificador de una sesión recién abierta."""
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=int(SESSION_DURATION.total_seconds()),
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    """Borra la cookie del navegador (cierre de sesión)."""
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


def get_current_session(request: Request, db: Session = Depends(get_db)) -> UserSession:
    """Sesión válida de la cookie o 401.

    La respuesta 401 es la misma si la cookie falta, es desconocida, está
    revocada o ha caducado.
    """
    user_session = get_active_session(db, request.cookies.get(SESSION_COOKIE_NAME))
    if user_session is None:
        raise not_authenticated()
    return user_session


def get_current_user(user_session: UserSession = Depends(get_current_session)) -> User:
    """Persona que ha iniciado sesión. Para las rutas que exigen sesión."""
    return user_session.user
