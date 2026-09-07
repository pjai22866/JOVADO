"""add cup_pattern_alerts table

Revision ID: 78d8eea1d646
Revises: 578c222588bd
Create Date: 2026-08-31 10:50:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '78d8eea1d646'
down_revision: Union[str, Sequence[str], None] = '578c222588bd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('cup_pattern_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('high_52w', sa.Float(), nullable=False),
    sa.Column('below_high_pct', sa.Float(), nullable=False),
    sa.Column('vol_x_avg', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_cup_pattern_alerts_as_of_date', 'cup_pattern_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_cup_pattern_alerts_as_of_date', table_name='cup_pattern_alerts', schema='india')
    op.drop_table('cup_pattern_alerts', schema='india')
