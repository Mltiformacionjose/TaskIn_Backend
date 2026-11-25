"""Papelera, eliminar la cuenta, antelación configurable y fecha obligatoria.

Propuesta v0.8 del modelo de datos (P-40), pendiente de la profesora, sobre
la v0.7 (0003, también pendiente). Requisitos posteriores:
- RF-18 y RF-30: `task_lists.deleted_at`, `tasks.deleted_at` y
  `tasks.deleted_by_id` (papelera de 30 días).
- RF-07: al eliminar una cuenta, `tasks.creator_id`, `activities.actor_id` y
  `activities.target_user_id` pasan a NULL (ON DELETE SET NULL) en lugar de
  impedirlo o borrar el historial.
- RF-27: `users.due_soon_days` (de 1 a 14 días; 2 por defecto, como hasta
  ahora).
- RF-28: `task_lists.due_date_required`.
- `activities` admite las acciones task_restored, list_deleted y
  list_restored.

Escrita a mano; tests/test_migrations.py comprueba que coincide con los
modelos. Para volver a la v0.7: `alembic downgrade 0003`. Al bajar se borra
de verdad lo que está en la papelera, las tareas cuyo autor eliminó su
cuenta y las entradas del historial que la v0.7 no admite.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-25 18:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: Union[str, Sequence[str], None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

V07_TASK_ACTIONS = "'task_created', 'task_updated', 'task_status_changed', 'task_deleted'"
V08_TASK_ACTIONS = V07_TASK_ACTIONS + ", 'task_restored'"
MEMBER_ACTIONS = "'member_joined', 'member_left', 'member_removed', 'owner_changed'"
V07_ACTIONS = f"{V07_TASK_ACTIONS}, {MEMBER_ACTIONS}, 'list_updated'"
V08_ACTIONS = f"{V08_TASK_ACTIONS}, {MEMBER_ACTIONS}, 'list_updated', 'list_deleted', 'list_restored'"


def _replace_fk(table: str, column: str, ondelete: str) -> None:
    name = f"{table}_{column}_fkey"
    op.drop_constraint(name, table, type_='foreignkey')
    op.create_foreign_key(name, table, 'users', [column], ['id'], ondelete=ondelete)


def _activity_checks(actions: str, task_actions: str, target: str) -> None:
    for name in ('ck_activities_action', 'ck_activities_task', 'ck_activities_target'):
        op.drop_constraint(name, 'activities', type_='check')
    op.create_check_constraint('ck_activities_action', 'activities', f"action IN ({actions})")
    op.create_check_constraint(
        'ck_activities_task', 'activities', f"(action IN ({task_actions})) = (task_title IS NOT NULL)"
    )
    op.create_check_constraint('ck_activities_target', 'activities', target)


def upgrade() -> None:
    """Añade la papelera, la antelación y la fecha obligatoria; permite eliminar cuentas."""
    op.add_column(
        'users', sa.Column('due_soon_days', sa.SmallInteger(), server_default=sa.text('2'), nullable=False)
    )
    op.create_check_constraint('ck_users_due_soon', 'users', 'due_soon_days BETWEEN 1 AND 14')

    op.add_column(
        'task_lists',
        sa.Column('due_date_required', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    )
    op.add_column('task_lists', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        'ix_task_lists_deleted', 'task_lists', ['deleted_at'],
        postgresql_where=sa.text('deleted_at IS NOT NULL'),
    )

    op.alter_column('tasks', 'creator_id', existing_type=sa.Integer(), nullable=True)
    _replace_fk('tasks', 'creator_id', 'SET NULL')
    op.add_column('tasks', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('tasks', sa.Column('deleted_by_id', sa.Integer(), nullable=True))
    op.create_foreign_key(
        'tasks_deleted_by_id_fkey', 'tasks', 'users', ['deleted_by_id'], ['id'], ondelete='SET NULL'
    )
    op.create_check_constraint(
        'ck_tasks_deleted', 'tasks', 'deleted_by_id IS NULL OR deleted_at IS NOT NULL'
    )
    op.create_index(
        'ix_tasks_deleted', 'tasks', ['deleted_at'], postgresql_where=sa.text('deleted_at IS NOT NULL')
    )

    op.alter_column('activities', 'actor_id', existing_type=sa.Integer(), nullable=True)
    _replace_fk('activities', 'actor_id', 'SET NULL')
    _replace_fk('activities', 'target_user_id', 'SET NULL')
    _activity_checks(
        V08_ACTIONS, V08_TASK_ACTIONS, f"action IN ({MEMBER_ACTIONS}) OR target_user_id IS NULL"
    )


def downgrade() -> None:
    """Vuelve a la v0.7. Borra lo que la v0.7 no puede guardar (ver arriba)."""
    op.execute("DELETE FROM task_lists WHERE deleted_at IS NOT NULL")
    op.execute("DELETE FROM tasks WHERE deleted_at IS NOT NULL OR creator_id IS NULL")
    op.execute(
        "DELETE FROM activities WHERE actor_id IS NULL"
        f" OR action NOT IN ({V07_ACTIONS})"
        f" OR (action IN ({MEMBER_ACTIONS}) AND target_user_id IS NULL)"
    )

    _activity_checks(
        V07_ACTIONS, V07_TASK_ACTIONS, f"(action IN ({MEMBER_ACTIONS})) = (target_user_id IS NOT NULL)"
    )
    _replace_fk('activities', 'target_user_id', 'CASCADE')
    _replace_fk('activities', 'actor_id', 'CASCADE')
    op.alter_column('activities', 'actor_id', existing_type=sa.Integer(), nullable=False)

    op.drop_index('ix_tasks_deleted', table_name='tasks')
    op.drop_constraint('ck_tasks_deleted', 'tasks', type_='check')
    op.drop_constraint('tasks_deleted_by_id_fkey', 'tasks', type_='foreignkey')
    op.drop_column('tasks', 'deleted_by_id')
    op.drop_column('tasks', 'deleted_at')
    _replace_fk('tasks', 'creator_id', 'RESTRICT')
    op.alter_column('tasks', 'creator_id', existing_type=sa.Integer(), nullable=False)

    op.drop_index('ix_task_lists_deleted', table_name='task_lists')
    op.drop_column('task_lists', 'deleted_at')
    op.drop_column('task_lists', 'due_date_required')

    op.drop_constraint('ck_users_due_soon', 'users', type_='check')
    op.drop_column('users', 'due_soon_days')
