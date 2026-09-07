"""add daily_breakout_alerts table

Revision ID: 283c51b38568
Revises: 984067e4f7d0
Create Date: 2026-08-31 10:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '283c51b38568'
down_revision: Union[str, Sequence[str], None] = '984067e4f7d0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('daily_breakout_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('high_20d', sa.Float(), nullable=False),
    sa.Column('vol_x_avg', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_daily_breakout_alerts_as_of_date', 'daily_breakout_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_daily_breakout_alerts_as_of_date', table_name='daily_breakout_alerts', schema='india')
    op.drop_table('daily_breakout_alerts', schema='india')
