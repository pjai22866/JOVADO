"""add ppc_alerts table

Revision ID: 1b8b296f9a73
Revises: 05cfda048b2f
Create Date: 2026-09-01 11:12:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '1b8b296f9a73'
down_revision: Union[str, Sequence[str], None] = '05cfda048b2f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('ppc_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('close_pos', sa.Float(), nullable=False),
    sa.Column('vol_x_avg', sa.Float(), nullable=False),
    sa.Column('turnover_cr', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_ppc_alerts_as_of_date', 'ppc_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_ppc_alerts_as_of_date', table_name='ppc_alerts', schema='india')
    op.drop_table('ppc_alerts', schema='india')
