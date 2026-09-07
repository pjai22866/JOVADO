"""add big_movers_alerts table

Revision ID: abc0525e8b77
Revises: 78d8eea1d646
Create Date: 2026-08-31 10:53:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'abc0525e8b77'
down_revision: Union[str, Sequence[str], None] = '78d8eea1d646'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('big_movers_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('low_126d', sa.Float(), nullable=False),
    sa.Column('x_from_low', sa.Float(), nullable=False),
    sa.Column('turnover_cr', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_big_movers_alerts_as_of_date', 'big_movers_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_big_movers_alerts_as_of_date', table_name='big_movers_alerts', schema='india')
    op.drop_table('big_movers_alerts', schema='india')
