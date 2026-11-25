"""Tabla activities: historial de actividad de una lista (RF-31; propuesta
v0.7 del modelo, migración 0003, pendiente de la profesora).

Una fila por acción: quién (actor), en qué lista, qué hizo y cuándo. Las
acciones de tarea guardan una copia del título, para que el historial siga
leyéndose cuando la tarea se borra (task_id pasa a NULL). Los cambios de
estado guardan el estado nuevo en `detail`, así cada cambio de estado queda
registrado con su autor y su hora (RN-16, RF-32). Las acciones de
participantes nombran a la persona afectada (target_user_id).

Propuesta v0.8 (migración 0004): nuevas acciones de la papelera
(task_restored, list_deleted, list_restored) y, al eliminar una cuenta
(RF-07), actor_id y target_user_id pasan a NULL en lugar de borrar la
entrada: el historial dice «usuario eliminado».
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
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

TASK_ACTIONS = (
    "task_created",
    "task_updated",
    "task_status_changed",
    "task_deleted",
    "task_restored",
)
MEMBER_ACTIONS = ("member_joined", "member_left", "member_removed", "owner_changed")
LIST_ACTIONS = ("list_updated", "list_deleted", "list_restored")
ACTIONS = TASK_ACTIONS + MEMBER_ACTIONS + LIST_ACTIONS


def _sql_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class Activity(Base):
    __tablename__ = "activities"

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    list_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("task_lists.id", ondelete="CASCADE"), nullable=False
    )
    # v0.8 (RF-07): NULL si la cuenta se ha eliminado; la entrada se conserva.
    actor_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    task_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("tasks.id", ondelete="SET NULL")
    )
    task_title: Mapped[str | None] = mapped_column(String(150))
    target_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL")
    )
    detail: Mapped[str | None] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(f"action IN ({_sql_list(ACTIONS)})", name="ck_activities_action"),
        CheckConstraint(
            f"(action IN ({_sql_list(TASK_ACTIONS)})) = (task_title IS NOT NULL)",
            name="ck_activities_task",
        ),
        # Solo las acciones de participantes nombran a otra persona (que puede
        # haber eliminado su cuenta: entonces es NULL).
        CheckConstraint(
            f"action IN ({_sql_list(MEMBER_ACTIONS)}) OR target_user_id IS NULL",
            name="ck_activities_target",
        ),
        CheckConstraint(
            "(action = 'task_status_changed') = "
            "(detail IS NOT NULL AND detail IN ('todo', 'in_progress', 'done'))",
            name="ck_activities_detail",
        ),
        # Historial de una lista, del más reciente al más antiguo.
        Index("ix_activities_list", "list_id", "created_at"),
        # Historial de estados de una tarea (RF-32).
        Index("ix_activities_task", "task_id"),
    )

    def __repr__(self) -> str:
        return f"Activity(id={self.id!r}, list_id={self.list_id!r}, action={self.action!r})"
