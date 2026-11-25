"""Esquemas de cuentas: registro, acceso, perfil, ajustes, contraseña, recuperación
y eliminación de la cuenta.

Los límites copian el modelo de datos v0.6 (users.username varchar(50),
users.email varchar(255)) y la contraseña mínima de 12 caracteres (RN-01,
CA-01). Los textos se recortan antes de validar.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

# Comprobación sencilla de forma, la misma que el frontend.
EMAIL_PATTERN = r"^[^\s@]+@[^\s@]+\.[^\s@]+$"
PASSWORD_MIN = 12
# Límite alto para que nadie envíe contraseñas enormes a Argon2.
PASSWORD_MAX = 128

Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Email = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=255, pattern=EMAIL_PATTERN)
]
NewPassword = Annotated[str, StringConstraints(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)]
AnyPassword = Annotated[str, StringConstraints(min_length=1, max_length=PASSWORD_MAX)]


class RegisterIn(BaseModel):
    username: Username
    email: Email
    password: NewPassword


class LoginIn(BaseModel):
    email: Email
    password: AnyPassword


class UserOut(BaseModel):
    """Perfil público: nunca incluye la contraseña ni datos de recuperación."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    email_verified: bool


DUE_SOON_MIN = 1
DUE_SOON_MAX = 14


class SettingsOut(BaseModel):
    """Ajuste de avisos (RF-04 y RF-36 unificados, P-16) y antelación de
    «próxima a vencer» en días (RF-27, propuesta v0.8)."""

    model_config = ConfigDict(from_attributes=True)

    notifications_enabled: bool
    due_soon_days: int


class SettingsPatch(BaseModel):
    """Solo cambian los campos enviados."""

    notifications_enabled: bool | None = None
    due_soon_days: Annotated[int, Field(ge=DUE_SOON_MIN, le=DUE_SOON_MAX)] | None = None

    @field_validator("notifications_enabled", "due_soon_days", mode="before")
    @classmethod
    def _not_null(cls, value):
        """Estos campos se pueden omitir, pero no enviar a null."""
        if value is None:
            raise ValueError("no puede ser null")
        return value


class ProfilePatch(BaseModel):
    """Cambiar el nombre de usuario o el correo (RF-05). Solo cambian los
    campos enviados. Cambiar el correo exige la contraseña actual."""

    username: Username | None = None
    email: Email | None = None
    current_password: AnyPassword | None = None

    @field_validator("username", "email", mode="before")
    @classmethod
    def _not_null(cls, value):
        """Estos campos se pueden omitir, pero no enviar a null."""
        if value is None:
            raise ValueError("no puede ser null")
        return value


class PasswordChangeIn(BaseModel):
    """Cambiar la contraseña con la sesión iniciada (RF-05)."""

    current_password: AnyPassword
    new_password: NewPassword


class AccountDeleteIn(BaseModel):
    """Eliminar la cuenta (RF-07, propuesta v0.8): pide la contraseña actual."""

    current_password: AnyPassword


class PasswordResetRequestIn(BaseModel):
    email: Email


class VerifyEmailIn(BaseModel):
    token: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class PasswordResetConfirmIn(BaseModel):
    token: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    password: NewPassword
