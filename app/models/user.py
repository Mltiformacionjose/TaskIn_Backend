"""Tabla users: cuenta de una persona registrada (modelo de datos v0.6, con
las propuestas v0.7 y v0.8 de las migraciones 0003 y 0004).

La recuperación de contraseña vive aquí: un único enlace activo por persona.
Pedir otro sustituye al anterior y usarlo deja reset_* a NULL. Igual con la
verificación del correo (RF-06, v0.7): verify_* es el enlace activo y
email_verified_at la fecha en que se verificó el correo actual (NULL si no). El nombre de
usuario y el correo son únicos sin distinguir mayúsculas (índices sobre
lower()).

Propuesta v0.8 (RF-27): due_soon_days, la antelación con la que una tarea
cuenta como «próxima a vencer» (de 1 a 14 días; 2 por defecto, RN-13).
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    username: Mapped[str] = mapped_column(String(50), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    notifications_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    reset_token_hash: Mapped[str | None] = mapped_column(String(255), unique=True)
    reset_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # Propuesta v0.7 (migración 0003, RF-06): al final, como las añade la migración.
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verify_token_hash: Mapped[str | None] = mapped_column(String(255), unique=True)
    verify_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Propuesta v0.8 (migración 0004, RF-27): días de antelación de «próxima a vencer».
    due_soon_days: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("2")
    )

    __table_args__ = (
        CheckConstraint(
            "(reset_token_hash IS NULL) = (reset_expires_at IS NULL)",
            name="ck_users_reset",
        ),
        CheckConstraint(
            "(verify_token_hash IS NULL) = (verify_expires_at IS NULL)",
            name="ck_users_verify",
        ),
        CheckConstraint("due_soon_days BETWEEN 1 AND 14", name="ck_users_due_soon"),
    )

    @property
    def email_verified(self) -> bool:
        """El correo actual está verificado (RF-06)."""
        return self.email_verified_at is not None

    def __repr__(self) -> str:
        return f"User(id={self.id!r}, username={self.username!r})"


Index("uq_users_username", func.lower(User.username), unique=True)
Index("uq_users_email", func.lower(User.email), unique=True)
