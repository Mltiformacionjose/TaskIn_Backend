"""Crea las tablas del modelo de datos v0.6 (definitivo).

Seis de las siete tablas: users, task_lists, tasks, task_assignees,
invitations y notifications. user_sessions espera a ADR-0008. Generada con
autogenerate desde los modelos ORM; la prueba tests/test_migrations.py
comprueba que el resultado coincide con ellos.

Revision ID: 0001
Revises:
Create Date: 2026-11-23 09:21:09.293899

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea las seis tablas con sus restricciones e índices."""
    op.create_table('users',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('username', sa.String(length=50), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('notifications_enabled', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('reset_token_hash', sa.String(length=255), nullable=True),
    sa.Column('reset_expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('(reset_token_hash IS NULL) = (reset_expires_at IS NULL)', name='ck_users_reset'),
    sa.PrimaryKeyConstraint('id', name=op.f('users_pkey')),
    sa.UniqueConstraint('reset_token_hash', name=op.f('users_reset_token_hash_key'))
    )
    op.create_index('uq_users_email', 'users', [sa.literal_column('lower(email)')], unique=True)
    op.create_index('uq_users_username', 'users', [sa.literal_column('lower(username)')], unique=True)
    op.create_table('task_lists',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('list_type', sa.String(length=20), nullable=False),
    sa.Column('owner_id', sa.Integer(), nullable=False),
    sa.Column('is_default', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("NOT is_default OR list_type = 'personal'", name='ck_task_lists_default'),
    sa.CheckConstraint("btrim(name) <> ''", name='ck_task_lists_name'),
    sa.CheckConstraint("list_type IN ('personal', 'shared')", name='ck_task_lists_type'),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('task_lists_owner_id_fkey'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('task_lists_pkey'))
    )
    op.create_index('ix_task_lists_owner', 'task_lists', ['owner_id'], unique=False)
    op.create_index('uq_task_lists_default', 'task_lists', ['owner_id'], unique=True, postgresql_where=sa.text('is_default'))
    op.create_table('invitations',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('list_id', sa.Integer(), nullable=False),
    sa.Column('invited_user_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'pending'"), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('responded_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(status = 'pending') = (responded_at IS NULL)", name='ck_invitations_responded'),
    sa.CheckConstraint("status IN ('pending', 'accepted', 'rejected', 'cancelled', 'removed')", name='ck_invitations_status'),
    sa.ForeignKeyConstraint(['invited_user_id'], ['users.id'], name=op.f('invitations_invited_user_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['list_id'], ['task_lists.id'], name=op.f('invitations_list_id_fkey'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('invitations_pkey'))
    )
    op.create_index('ix_invitations_user', 'invitations', ['invited_user_id', 'status'], unique=False)
    op.create_index('uq_invitations_active', 'invitations', ['list_id', 'invited_user_id'], unique=True, postgresql_where=sa.text("status IN ('pending', 'accepted')"))
    op.create_table('tasks',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('list_id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=150), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('due_date', sa.Date(), nullable=True),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'todo'"), nullable=False),
    sa.Column('creator_id', sa.Integer(), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(status = 'done') = (completed_at IS NOT NULL)", name='ck_tasks_completed'),
    sa.CheckConstraint("btrim(title) <> ''", name='ck_tasks_title'),
    sa.CheckConstraint("status IN ('todo', 'in_progress', 'done')", name='ck_tasks_status'),
    sa.ForeignKeyConstraint(['creator_id'], ['users.id'], name=op.f('tasks_creator_id_fkey'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['list_id'], ['task_lists.id'], name=op.f('tasks_list_id_fkey'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('tasks_pkey'))
    )
    op.create_index('ix_tasks_creator', 'tasks', ['creator_id'], unique=False)
    op.create_index('ix_tasks_list_status', 'tasks', ['list_id', 'status'], unique=False)
    op.create_table('notifications',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('notification_type', sa.String(length=30), nullable=False),
    sa.Column('task_id', sa.Integer(), nullable=True),
    sa.Column('invitation_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(notification_type IN ('task_assigned', 'task_overdue') AND task_id IS NOT NULL AND invitation_id IS NULL) OR (notification_type = 'invitation_received' AND invitation_id IS NOT NULL AND task_id IS NULL)", name='ck_notifications_target'),
    sa.CheckConstraint("notification_type IN ('task_assigned', 'task_overdue', 'invitation_received')", name='ck_notifications_type'),
    sa.ForeignKeyConstraint(['invitation_id'], ['invitations.id'], name=op.f('notifications_invitation_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['task_id'], ['tasks.id'], name=op.f('notifications_task_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('notifications_user_id_fkey'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('notifications_pkey'))
    )
    op.create_index('ix_notifications_user', 'notifications', ['user_id', sa.literal_column('created_at DESC')], unique=False)
    op.create_index('uq_notifications_overdue', 'notifications', ['user_id', 'task_id'], unique=True, postgresql_where=sa.text("notification_type = 'task_overdue'"))
    op.create_table('task_assignees',
    sa.Column('task_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('assigned_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['task_id'], ['tasks.id'], name=op.f('task_assignees_task_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('task_assignees_user_id_fkey'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('task_id', 'user_id', name=op.f('task_assignees_pkey'))
    )
    op.create_index('ix_task_assignees_user', 'task_assignees', ['user_id'], unique=False)


def downgrade() -> None:
    """Borra las seis tablas en orden inverso a sus dependencias."""
    op.drop_index('ix_task_assignees_user', table_name='task_assignees')
    op.drop_table('task_assignees')
    op.drop_index('uq_notifications_overdue', table_name='notifications', postgresql_where=sa.text("notification_type = 'task_overdue'"))
    op.drop_index('ix_notifications_user', table_name='notifications')
    op.drop_table('notifications')
    op.drop_index('ix_tasks_list_status', table_name='tasks')
    op.drop_index('ix_tasks_creator', table_name='tasks')
    op.drop_table('tasks')
    op.drop_index('uq_invitations_active', table_name='invitations', postgresql_where=sa.text("status IN ('pending', 'accepted')"))
    op.drop_index('ix_invitations_user', table_name='invitations')
    op.drop_table('invitations')
    op.drop_index('uq_task_lists_default', table_name='task_lists', postgresql_where=sa.text('is_default'))
    op.drop_index('ix_task_lists_owner', table_name='task_lists')
    op.drop_table('task_lists')
    op.drop_index('uq_users_username', table_name='users')
    op.drop_index('uq_users_email', table_name='users')
    op.drop_table('users')
