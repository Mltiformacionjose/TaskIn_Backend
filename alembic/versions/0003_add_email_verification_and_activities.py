"""Verificación del correo (RF-06) e historial de actividad (RF-31).

Propuesta v0.7 del modelo de datos (P-37), pendiente de la profesora: el
modelo v0.6 aprobado (P-22) no cambia en nada más. Añade a users el enlace
de verificación (verify_*) y la fecha de verificación, y crea la tabla
activities. Las cuentas que ya existen quedan sin verificar. Generada con
autogenerate desde los modelos (más el CHECK ck_users_verify, que
autogenerate no detecta); tests/test_migrations.py comprueba que coincide.
Para volver al modelo v0.6: `alembic downgrade 0002`.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-25 09:52:17.913243

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea activities y añade la verificación del correo a users."""
    op.create_table('activities',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('list_id', sa.Integer(), nullable=False),
    sa.Column('actor_id', sa.Integer(), nullable=False),
    sa.Column('action', sa.String(length=30), nullable=False),
    sa.Column('task_id', sa.Integer(), nullable=True),
    sa.Column('task_title', sa.String(length=150), nullable=True),
    sa.Column('target_user_id', sa.Integer(), nullable=True),
    sa.Column('detail', sa.String(length=30), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(action = 'task_status_changed') = (detail IS NOT NULL AND detail IN ('todo', 'in_progress', 'done'))", name='ck_activities_detail'),
    sa.CheckConstraint("(action IN ('member_joined', 'member_left', 'member_removed', 'owner_changed')) = (target_user_id IS NOT NULL)", name='ck_activities_target'),
    sa.CheckConstraint("(action IN ('task_created', 'task_updated', 'task_status_changed', 'task_deleted')) = (task_title IS NOT NULL)", name='ck_activities_task'),
    sa.CheckConstraint("action IN ('task_created', 'task_updated', 'task_status_changed', 'task_deleted', 'member_joined', 'member_left', 'member_removed', 'owner_changed', 'list_updated')", name='ck_activities_action'),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], name=op.f('activities_actor_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['list_id'], ['task_lists.id'], name=op.f('activities_list_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['target_user_id'], ['users.id'], name=op.f('activities_target_user_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['task_id'], ['tasks.id'], name=op.f('activities_task_id_fkey'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('activities_pkey'))
    )
    op.create_index('ix_activities_list', 'activities', ['list_id', 'created_at'], unique=False)
    op.create_index('ix_activities_task', 'activities', ['task_id'], unique=False)
    op.add_column('users', sa.Column('email_verified_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('users', sa.Column('verify_token_hash', sa.String(length=255), nullable=True))
    op.add_column('users', sa.Column('verify_expires_at', sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint(op.f('users_verify_token_hash_key'), 'users', ['verify_token_hash'])
    op.create_check_constraint(
        'ck_users_verify', 'users', '(verify_token_hash IS NULL) = (verify_expires_at IS NULL)'
    )


def downgrade() -> None:
    """Vuelve al modelo v0.6: borra activities y las columnas de verificación."""
    op.drop_constraint('ck_users_verify', 'users', type_='check')
    op.drop_constraint(op.f('users_verify_token_hash_key'), 'users', type_='unique')
    op.drop_column('users', 'verify_expires_at')
    op.drop_column('users', 'verify_token_hash')
    op.drop_column('users', 'email_verified_at')
    op.drop_index('ix_activities_task', table_name='activities')
    op.drop_index('ix_activities_list', table_name='activities')
    op.drop_table('activities')
