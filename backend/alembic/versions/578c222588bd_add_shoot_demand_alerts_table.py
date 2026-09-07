"""add shoot_demand_alerts table

Revision ID: 578c222588bd
Revises: 50805f9ff3a0
Create Date: 2026-08-31 10:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '578c222588bd'
down_revision: Union[str, Sequence[str], None] = '50805f9ff3a0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('shoot_demand_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('today_gain_pct', sa.Float(), nullable=False),
    sa.Column('prev_chg_pct', sa.Float(), nullable=False),
    sa.Column('prev2_chg_pct', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_shoot_demand_alerts_as_of_date', 'shoot_demand_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_shoot_demand_alerts_as_of_date', table_name='shoot_demand_alerts', schema='india')
    op.drop_table('shoot_demand_alerts', schema='india')
