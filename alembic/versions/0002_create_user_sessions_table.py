"""Crea la tabla user_sessions (modelo de datos v0.6, ADR-0008).

Sesiones abiertas: solo el hash SHA-256 del identificador de la cookie,
expiración fija y revocación. Generada con autogenerate desde el modelo
UserSession; tests/test_migrations.py comprueba que coincide con él.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-23 09:59:00.515915

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea user_sessions con su restricción de caducidad e índice."""
    op.create_table('user_sessions',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('expires_at > created_at', name='ck_user_sessions_expiry'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('user_sessions_user_id_fkey'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('user_sessions_pkey')),
    sa.UniqueConstraint('token_hash', name=op.f('user_sessions_token_hash_key'))
    )
    op.create_index('ix_user_sessions_user', 'user_sessions', ['user_id'], unique=False)


def downgrade() -> None:
    """Borra user_sessions."""
    op.drop_index('ix_user_sessions_user', table_name='user_sessions')
    op.drop_table('user_sessions')
