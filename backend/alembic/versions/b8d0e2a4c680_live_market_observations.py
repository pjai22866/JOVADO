"""Persist minute market observations and resumable collector progress."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision='b8d0e2a4c680'
down_revision='a7c9e1f3b567'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('live_market_observations',
        sa.Column('session_date',sa.Date(),nullable=False),
        sa.Column('bucket',postgresql.TIMESTAMP(timezone=True),primary_key=True),
        sa.Column('observed_at',postgresql.TIMESTAMP(timezone=True),nullable=False),
        sa.Column('payload',postgresql.JSONB(),nullable=False),schema='india')
    op.create_index('ix_live_market_observations_session','live_market_observations',['session_date','bucket'],schema='india')
    op.create_table('live_collector_state',sa.Column('key',sa.String(),primary_key=True),
        sa.Column('payload',postgresql.JSONB(),nullable=False),
        sa.Column('updated_at',postgresql.TIMESTAMP(timezone=True),nullable=False),schema='india')


def downgrade():
    op.drop_table('live_collector_state',schema='india')
    op.drop_index('ix_live_market_observations_session',table_name='live_market_observations',schema='india')
    op.drop_table('live_market_observations',schema='india')
