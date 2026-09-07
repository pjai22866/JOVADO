"""add price/rsi/sector to scan_hub_symbol_context

Revision ID: 6f27cc6e67ab
Revises: 6043b591a6db
Create Date: 2026-09-03 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '6f27cc6e67ab'
down_revision: Union[str, Sequence[str], None] = '6043b591a6db'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('scan_hub_symbol_context', sa.Column('ltp', sa.Float(), nullable=True), schema='india')
    op.add_column('scan_hub_symbol_context', sa.Column('chg_pct', sa.Float(), nullable=True), schema='india')
    op.add_column('scan_hub_symbol_context', sa.Column('rsi', sa.Float(), nullable=True), schema='india')
    op.add_column('scan_hub_symbol_context', sa.Column('sector', sa.String(), nullable=True), schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('scan_hub_symbol_context', 'sector', schema='india')
    op.drop_column('scan_hub_symbol_context', 'rsi', schema='india')
    op.drop_column('scan_hub_symbol_context', 'chg_pct', schema='india')
    op.drop_column('scan_hub_symbol_context', 'ltp', schema='india')
