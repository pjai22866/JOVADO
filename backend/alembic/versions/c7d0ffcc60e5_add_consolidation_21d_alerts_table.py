"""add consolidation_21d_alerts table

Revision ID: c7d0ffcc60e5
Revises: abc0525e8b77
Create Date: 2026-09-01 10:23:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'c7d0ffcc60e5'
down_revision: Union[str, Sequence[str], None] = 'abc0525e8b77'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('consolidation_21d_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('high_21d', sa.Float(), nullable=False),
    sa.Column('vol_x_avg', sa.Float(), nullable=False),
    sa.Column('range_pct', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_consolidation_21d_alerts_as_of_date', 'consolidation_21d_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_consolidation_21d_alerts_as_of_date', table_name='consolidation_21d_alerts', schema='india')
    op.drop_table('consolidation_21d_alerts', schema='india')
