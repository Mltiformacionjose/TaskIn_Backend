"""Tabla invitations: invitación a una lista compartida (modelo de datos v0.6).

También es la membresía: una invitación 'accepted' da acceso a la lista y
'removed' significa que el propietario expulsó a esa persona. Por lista y
persona hay como mucho una invitación pendiente o aceptada. Quién puede
invitar y los cambios de estado los aplica el backend (reglas 4 a 7 del SQL
de referencia).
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
from app.models.task_list import TaskList
from app.models.user import User

INVITATION_STATUSES = ("pending", "accepted", "rejected", "cancelled", "removed")


class Invitation(Base):
    __tablename__ = "invitations"

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    list_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("task_lists.id", ondelete="CASCADE"), nullable=False
    )
    invited_user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'pending'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    task_list: Mapped[TaskList] = relationship()
    invited_user: Mapped[User] = relationship()

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'cancelled', 'removed')",
            name="ck_invitations_status",
        ),
        CheckConstraint(
            "(status = 'pending') = (responded_at IS NULL)",
            name="ck_invitations_responded",
        ),
        # Como mucho una invitación pendiente o aceptada por lista y persona.
        Index(
            "uq_invitations_active",
            "list_id",
            "invited_user_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'accepted')"),
        ),
        # Invitaciones recibidas (WF-013) y listas de un participante (WF-002).
        Index("ix_invitations_user", "invited_user_id", "status"),
    )

    def __repr__(self) -> str:
        return f"Invitation(id={self.id!r}, list_id={self.list_id!r}, status={self.status!r})"
