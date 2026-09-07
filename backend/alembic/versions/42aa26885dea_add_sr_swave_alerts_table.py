"""add sr_swave_alerts table

Revision ID: 42aa26885dea
Revises: 8b965704d52b
Create Date: 2026-09-01 17:28:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '42aa26885dea'
down_revision: Union[str, Sequence[str], None] = '8b965704d52b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('sr_swave_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('rsi9_daily', sa.Float(), nullable=False),
    sa.Column('rsi9_weekly', sa.Float(), nullable=False),
    sa.Column('rsi9_monthly', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_sr_swave_alerts_as_of_date', 'sr_swave_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_sr_swave_alerts_as_of_date', table_name='sr_swave_alerts', schema='india')
    op.drop_table('sr_swave_alerts', schema='india')
