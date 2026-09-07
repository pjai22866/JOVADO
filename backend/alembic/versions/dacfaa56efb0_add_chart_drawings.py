"""add chart_drawings

Revision ID: dacfaa56efb0
Revises: 6f27cc6e67ab
Create Date: 2026-09-03 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'dacfaa56efb0'
down_revision: Union[str, Sequence[str], None] = '6f27cc6e67ab'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'chart_drawings',
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('symbol', sa.String(), nullable=False),
        sa.Column('timeframe', sa.String(), nullable=False),
        sa.Column('chart_context', sa.String(), nullable=False),
        sa.Column('tool_type', sa.String(), nullable=False),
        sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        schema='india',
    )
    op.create_index(
        'ix_chart_drawings_lookup',
        'chart_drawings',
        ['symbol', 'timeframe', 'chart_context'],
        unique=False,
        schema='india',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_chart_drawings_lookup', table_name='chart_drawings', schema='india')
    op.drop_table('chart_drawings', schema='india')
