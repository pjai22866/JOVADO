"""add vcp_weekly_alerts table

Revision ID: 761d9fbf46db
Revises: c7d0ffcc60e5
Create Date: 2026-09-01 10:42:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '761d9fbf46db'
down_revision: Union[str, Sequence[str], None] = 'c7d0ffcc60e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('vcp_weekly_alerts',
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
    op.create_index('ix_india_vcp_weekly_alerts_as_of_date', 'vcp_weekly_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_vcp_weekly_alerts_as_of_date', table_name='vcp_weekly_alerts', schema='india')
    op.drop_table('vcp_weekly_alerts', schema='india')
