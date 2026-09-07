"""add bullish_swing_alerts table

Revision ID: 9c980c61496b
Revises: 1b8b296f9a73
Create Date: 2026-09-01 11:17:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '9c980c61496b'
down_revision: Union[str, Sequence[str], None] = '1b8b296f9a73'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('bullish_swing_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('pct_of_250d_high', sa.Float(), nullable=False),
    sa.Column('ema10', sa.Float(), nullable=False),
    sa.Column('ema50', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_bullish_swing_alerts_as_of_date', 'bullish_swing_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_bullish_swing_alerts_as_of_date', table_name='bullish_swing_alerts', schema='india')
    op.drop_table('bullish_swing_alerts', schema='india')
