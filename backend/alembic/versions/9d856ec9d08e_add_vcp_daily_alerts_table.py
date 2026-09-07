"""add vcp_daily_alerts table

Revision ID: 9d856ec9d08e
Revises: 761d9fbf46db
Create Date: 2026-09-01 10:47:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '9d856ec9d08e'
down_revision: Union[str, Sequence[str], None] = '761d9fbf46db'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('vcp_daily_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('ema13', sa.Float(), nullable=False),
    sa.Column('sma50', sa.Float(), nullable=False),
    sa.Column('last_range', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_vcp_daily_alerts_as_of_date', 'vcp_daily_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_vcp_daily_alerts_as_of_date', table_name='vcp_daily_alerts', schema='india')
    op.drop_table('vcp_daily_alerts', schema='india')
