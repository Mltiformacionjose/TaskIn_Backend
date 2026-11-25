"""Tabla tasks: tarea de una lista (modelo de datos v0.6).

Toda tarea pertenece a una lista; al borrar la lista se borran sus tareas.
completed_at existe si y solo si el estado es 'done'. Fijarlo al completar,
borrarlo al reabrir y actualizar updated_at en cada edición lo hace el
backend (regla 9 del SQL de referencia); onupdate cubre las ediciones
hechas con el ORM.

Propuesta v0.8 (migración 0004):
- creator_id pasa a admitir NULL (ON DELETE SET NULL): al eliminar una
  cuenta (RF-07), sus tareas siguen con autor «usuario eliminado».
- deleted_at y deleted_by_id (RF-30): la tarea está en la papelera. La
  recupera cualquier miembro de la lista; a los 30 días se borra de verdad.
"""

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.task_list import TaskList
from app.models.user import User

TASK_STATUSES = ("todo", "in_progress", "done")


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    list_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("task_lists.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'todo'")
    )
    # v0.8 (RF-07): NULL si la cuenta de quien la creó se ha eliminado.
    creator_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL")
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    # Propuesta v0.8 (migración 0004, RF-30): papelera de tareas.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL")
    )

    task_list: Mapped[TaskList] = relationship()
    creator: Mapped[User | None] = relationship(foreign_keys=[creator_id])

    __table_args__ = (
        CheckConstraint("btrim(title) <> ''", name="ck_tasks_title"),
        CheckConstraint(
            "status IN ('todo', 'in_progress', 'done')", name="ck_tasks_status"
        ),
        CheckConstraint(
            "(status = 'done') = (completed_at IS NOT NULL)", name="ck_tasks_completed"
        ),
        Index("ix_tasks_list_status", "list_id", "status"),
        Index("ix_tasks_creator", "creator_id"),
        CheckConstraint(
            "deleted_by_id IS NULL OR deleted_at IS NOT NULL", name="ck_tasks_deleted"
        ),
        Index("ix_tasks_deleted", "deleted_at", postgresql_where=text("deleted_at IS NOT NULL")),
    )

    def __repr__(self) -> str:
        return f"Task(id={self.id!r}, title={self.title!r}, status={self.status!r})"
