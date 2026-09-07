"""add ind_strong_alerts table

Revision ID: 8b965704d52b
Revises: 7458d881d981
Create Date: 2026-09-01 17:21:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '8b965704d52b'
down_revision: Union[str, Sequence[str], None] = '7458d881d981'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('ind_strong_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('turnover_cr', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_ind_strong_alerts_as_of_date', 'ind_strong_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_ind_strong_alerts_as_of_date', table_name='ind_strong_alerts', schema='india')
    op.drop_table('ind_strong_alerts', schema='india')
