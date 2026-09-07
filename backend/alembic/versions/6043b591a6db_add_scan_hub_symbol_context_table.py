"""add scan_hub_symbol_context table

Revision ID: 6043b591a6db
Revises: 42aa26885dea
Create Date: 2026-09-02 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '6043b591a6db'
down_revision: Union[str, Sequence[str], None] = '42aa26885dea'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('scan_hub_symbol_context',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('date', sa.Date(), nullable=False),
    sa.Column('obv_trend', sa.String(), nullable=False),
    sa.Column('divergence', sa.String(), nullable=False),
    sa.Column('deliv_pct', sa.Float(), nullable=True),
    sa.Column('deliv_avg_20d', sa.Float(), nullable=True),
    sa.Column('deliv_state', sa.String(), nullable=False),
    sa.Column('seasonality_return', sa.Float(), nullable=True),
    sa.Column('seasonality_win_rate', sa.Float(), nullable=True),
    sa.Column('seasonality_years', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('symbol'),
    schema='india'
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('scan_hub_symbol_context', schema='india')
