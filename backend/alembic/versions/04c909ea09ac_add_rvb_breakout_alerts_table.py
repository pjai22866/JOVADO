"""add rvb_breakout_alerts table

Revision ID: 04c909ea09ac
Revises: 9c980c61496b
Create Date: 2026-09-01 11:21:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '04c909ea09ac'
down_revision: Union[str, Sequence[str], None] = '9c980c61496b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('rvb_breakout_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('upper_band', sa.Float(), nullable=False),
    sa.Column('lower_band', sa.Float(), nullable=False),
    sa.Column('band_width_pct', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_rvb_breakout_alerts_as_of_date', 'rvb_breakout_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_rvb_breakout_alerts_as_of_date', table_name='rvb_breakout_alerts', schema='india')
    op.drop_table('rvb_breakout_alerts', schema='india')
