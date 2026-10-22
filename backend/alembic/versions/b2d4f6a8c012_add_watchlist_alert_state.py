"""Remember the last checked watchlist evidence for change notifications."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'b2d4f6a8c012'
down_revision = 'e1f3a6d9c2b7'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('telegram_watchlist_state',
        sa.Column('symbol', sa.String(), sa.ForeignKey('india.manual_watchlist_items.symbol', ondelete='CASCADE'), primary_key=True),
        sa.Column('as_of_date', sa.Date(), nullable=False),
        sa.Column('payload', postgresql.JSONB(), nullable=False), schema='india')


def downgrade():
    op.drop_table('telegram_watchlist_state', schema='india')
