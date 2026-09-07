"""add css_alerts table

Revision ID: 7458d881d981
Revises: 6595a57a9df3
Create Date: 2026-09-01 17:16:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '7458d881d981'
down_revision: Union[str, Sequence[str], None] = '6595a57a9df3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('css_alerts',
    sa.Column('symbol', sa.String(), nullable=False),
    sa.Column('as_of_date', sa.Date(), nullable=False),
    sa.Column('computed_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('engine_version', sa.String(), nullable=False),
    sa.Column('close', sa.Float(), nullable=False),
    sa.Column('rsi5', sa.Float(), nullable=False),
    sa.Column('sma50', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'as_of_date'),
    schema='india'
    )
    op.create_index('ix_india_css_alerts_as_of_date', 'css_alerts', ['as_of_date'], unique=False, schema='india')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_india_css_alerts_as_of_date', table_name='css_alerts', schema='india')
    op.drop_table('css_alerts', schema='india')
