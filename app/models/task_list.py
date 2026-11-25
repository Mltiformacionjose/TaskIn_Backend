"""Tabla task_lists: lista personal o compartida (modelo de datos v0.6).

Cada lista tiene un único propietario. is_default marca la lista personal
«Mis tareas» que se crea al registrarse; allí van las tareas que la persona
no pone en otra lista. Solo puede haber una por persona y siempre es
personal. Que no se elimine ni se convierta en compartida lo aplica el
backend (regla 2 del SQL de referencia).

Propuesta v0.8 (migración 0004):
- due_date_required (RF-28): las tareas nuevas, y las que se editen, tienen
  que llevar fecha límite.
- deleted_at (RF-18): la lista está en la papelera desde esa fecha. Solo el
  propietario la ve allí y la recupera; a los 30 días se borra de verdad.
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.user import User

LIST_TYPES = ("personal", "shared")


class TaskList(Base):
    __tablename__ = "task_lists"

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    list_type: Mapped[str] = mapped_column(String(20), nullable=False)
    owner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # Propuesta v0.8 (migración 0004): al final, como las añade la migración.
    due_date_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    owner: Mapped[User] = relationship()

    __table_args__ = (
        CheckConstraint(
            "list_type IN ('personal', 'shared')", name="ck_task_lists_type"
        ),
        CheckConstraint("btrim(name) <> ''", name="ck_task_lists_name"),
        CheckConstraint(
            "NOT is_default OR list_type = 'personal'", name="ck_task_lists_default"
        ),
        Index("ix_task_lists_owner", "owner_id"),
        # Una sola lista por defecto por persona.
        Index(
            "uq_task_lists_default",
            "owner_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
        # La papelera: solo las listas borradas (borrado definitivo a los 30 días).
        Index("ix_task_lists_deleted", "deleted_at", postgresql_where=text("deleted_at IS NOT NULL")),
    )

    def __repr__(self) -> str:
        return f"TaskList(id={self.id!r}, name={self.name!r}, type={self.list_type!r})"
