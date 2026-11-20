"""Tabla task_assignees: responsables de una tarea (modelo de datos v0.6).

Relación directa con users. Que el responsable sea miembro de la lista de la
tarea lo comprueba el backend (regla 8 del SQL de referencia). Al borrar la
tarea o la persona se borra la asignación.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.task import Task
from app.models.user import User


class TaskAssignee(Base):
    __tablename__ = "task_assignees"

    task_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    task: Mapped[Task] = relationship()
    user: Mapped[User] = relationship()

    __table_args__ = (Index("ix_task_assignees_user", "user_id"),)

    def __repr__(self) -> str:
        return f"TaskAssignee(task_id={self.task_id!r}, user_id={self.user_id!r})"
