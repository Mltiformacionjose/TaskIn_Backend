"""Tabla notifications: avisos internos (modelo de datos v0.6).

Tipos: tarea asignada, tarea vencida e invitación recibida. Los avisos de
tarea apuntan a una tarea y el de invitación a una invitación, nunca a las
dos. Hay un único aviso de vencimiento por persona y tarea. Respetar
notifications_enabled y no avisar al autor lo hace el backend (regla 10 del
SQL de referencia).
"""

from datetime import datetime

from sqlalchemy import (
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
from app.models.invitation import Invitation
from app.models.task import Task
from app.models.user import User

NOTIFICATION_TYPES = ("task_assigned", "task_overdue", "invitation_received")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    notification_type: Mapped[str] = mapped_column(String(30), nullable=False)
    task_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("tasks.id", ondelete="CASCADE")
    )
    invitation_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("invitations.id", ondelete="CASCADE")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()
    task: Mapped[Task | None] = relationship()
    invitation: Mapped[Invitation | None] = relationship()

    __table_args__ = (
        CheckConstraint(
            "notification_type IN ('task_assigned', 'task_overdue', 'invitation_received')",
            name="ck_notifications_type",
        ),
        CheckConstraint(
            "(notification_type IN ('task_assigned', 'task_overdue')"
            " AND task_id IS NOT NULL AND invitation_id IS NULL)"
            " OR (notification_type = 'invitation_received'"
            " AND invitation_id IS NOT NULL AND task_id IS NULL)",
            name="ck_notifications_target",
        ),
        # Un único aviso de vencimiento por persona y tarea.
        Index(
            "uq_notifications_overdue",
            "user_id",
            "task_id",
            unique=True,
            postgresql_where=text("notification_type = 'task_overdue'"),
        ),
    )

    def __repr__(self) -> str:
        return f"Notification(id={self.id!r}, type={self.notification_type!r})"


# Avisos de una persona, del más reciente al más antiguo.
Index("ix_notifications_user", Notification.user_id, Notification.created_at.desc())
