"""add ema20_chartink_alerts table

Revision ID: 1a0a6a27130b
Revises: 9d856ec9d08e
Create Date: 2026-09-01 11:02:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '1a0a6a27130b'
down_revision: Union[str, Sequence[str], None] = '9d856ec9d08e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('ema20_chartink_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('ema20', sa.Float(), nullable=False),
    sa.Column('chg_pct', sa.Float(), nullable=False),
    sa.Column('deliv_pct', sa.Float(), nullable=False),
    sa.Column('turnover_cr', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_ema20_chartink_alerts_as_of_date', 'ema20_chartink_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_ema20_chartink_alerts_as_of_date', table_name='ema20_chartink_alerts', schema='india')
    op.drop_table('ema20_chartink_alerts', schema='india')
