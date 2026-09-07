"""add tight_base_3w_alerts table

Revision ID: bd71256d1fa4
Revises: 04c909ea09ac
Create Date: 2026-09-01 11:26:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'bd71256d1fa4'
down_revision: Union[str, Sequence[str], None] = '04c909ea09ac'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('tight_base_3w_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('ratio_3w', sa.Float(), nullable=False),
    sa.Column('range_3w_pct', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_tight_base_3w_alerts_as_of_date', 'tight_base_3w_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_tight_base_3w_alerts_as_of_date', table_name='tight_base_3w_alerts', schema='india')
    op.drop_table('tight_base_3w_alerts', schema='india')
