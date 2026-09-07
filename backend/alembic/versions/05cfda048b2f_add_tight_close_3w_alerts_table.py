"""add tight_close_3w_alerts table

Revision ID: 05cfda048b2f
Revises: 1a0a6a27130b
Create Date: 2026-09-01 11:07:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '05cfda048b2f'
down_revision: Union[str, Sequence[str], None] = '1a0a6a27130b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('tight_close_3w_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('close_range_3w_pct', sa.Float(), nullable=False),
    sa.Column('vs_63d_low_pct', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_tight_close_3w_alerts_as_of_date', 'tight_close_3w_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_tight_close_3w_alerts_as_of_date', table_name='tight_close_3w_alerts', schema='india')
    op.drop_table('tight_close_3w_alerts', schema='india')
