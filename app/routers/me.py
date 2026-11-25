"""Rutas de la persona que ha iniciado sesión: /me (RF-02, RF-04 a RF-07, RF-27, RF-36, RF-38)."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.errors import ApiError
from app.db.session import get_db
from app.dependencies.auth import clear_session_cookie, get_current_session, get_current_user
from app.models import User, UserSession
from app.schemas.accounts import (
    AccountDeleteIn,
    PasswordChangeIn,
    ProfilePatch,
    SettingsOut,
    SettingsPatch,
    UserOut,
)
from app.schemas.tasks import MyTaskOut, MyTasksScope
from app.services import accounts, tasks

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=UserOut)
def read_me(user: User = Depends(get_current_user)):
    return user


def _password_attempt(user: User, password: str | None) -> None:
    """Comprueba la contraseña actual con el límite de intentos del inicio de
    sesión (10 fallos en 15 minutos por cuenta): 400 si falla y 429 si hay
    demasiados fallos."""
    key = f"user:{user.id}"
    rate_limit.check(rate_limit.login_limiter, key)
    try:
        accounts.check_current_password(user, password)
    except ApiError:
        rate_limit.login_limiter.hit(key)
        raise
    rate_limit.login_limiter.reset(key)


@router.patch("", response_model=UserOut)
def update_profile(
    data: ProfilePatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Cambia el nombre de usuario o el correo; el correo exige la contraseña actual."""
    if accounts.email_changes(user, data):
        _password_attempt(user, data.current_password)
    return accounts.update_profile(db, user, data)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    data: PasswordChangeIn,
    user_session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> None:
    """Cambia la contraseña; cierra las demás sesiones y la actual sigue abierta."""
    _password_attempt(user_session.user, data.current_password)
    accounts.change_password(db, user_session.user, user_session, data)


@router.post("/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    data: AccountDeleteIn,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Elimina la cuenta con la contraseña actual (RF-07) y borra la cookie.

    409 si aún es propietaria de listas compartidas.
    """
    _password_attempt(user, data.current_password)
    accounts.delete_account(db, user)
    clear_session_cookie(response)


@router.post("/verify-email", status_code=status.HTTP_204_NO_CONTENT)
def resend_verification(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> None:
    """Envía otro enlace de verificación del correo (RF-06). 5 por hora."""
    key = f"verify:{user.id}"
    rate_limit.check(rate_limit.reset_limiter, key)
    rate_limit.reset_limiter.hit(key)
    accounts.resend_verification(db, user)


@router.get("/settings", response_model=SettingsOut)
def read_settings(user: User = Depends(get_current_user)):
    return user


@router.patch("/settings", response_model=SettingsOut)
def update_settings(
    data: SettingsPatch,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Avisos internos activados o no y antelación de «próxima a vencer» (1 a 14 días)."""
    return accounts.update_settings(db, user, data)


@router.get("/tasks", response_model=list[MyTaskOut])
def read_my_tasks(
    scope: MyTasksScope = "all",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mis tareas en todas mis listas: todas, creadas por mí o asignadas a mí (P-34)."""
    return tasks.my_tasks(db, user, scope)
