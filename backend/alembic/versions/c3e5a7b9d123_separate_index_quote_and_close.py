"""Separate live quotes from completed index closes; preserve suspect rows."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'c3e5a7b9d123'
down_revision = 'b2d4f6a8c012'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('index_value_history', sa.Column('source', sa.String(), nullable=False, server_default='legacy_unverified'), schema='india')
    op.add_column('index_value_history', sa.Column('verified_at', postgresql.TIMESTAMP(timezone=True)), schema='india')
    op.create_table('index_quote_latest',
        sa.Column('index_name', sa.String(), primary_key=True),
        sa.Column('payload', postgresql.JSONB(), nullable=False),
        sa.Column('fetched_at', postgresql.TIMESTAMP(timezone=True), nullable=False), schema='india')
    op.create_table('index_history_quarantine',
        sa.Column('index_name', sa.String(), primary_key=True),
        sa.Column('date', sa.Date(), primary_key=True),
        sa.Column('value', sa.Float(), nullable=False),
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('reason', sa.String(), nullable=False),
        sa.Column('quarantined_at', postgresql.TIMESTAMP(timezone=True), nullable=False), schema='india')
    op.execute('''INSERT INTO india.index_history_quarantine(index_name,date,value,source,reason,quarantined_at)
      SELECT index_name,date,value,source,'Original mixed-source record before official re-verification',CURRENT_TIMESTAMP
      FROM india.index_value_history ON CONFLICT DO NOTHING''')
    op.create_table('index_membership_archive',
        sa.Column('id', sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column('index_name', sa.String(), nullable=False),
        sa.Column('symbols', postgresql.JSONB(), nullable=False),
        sa.Column('source_url', sa.String(), nullable=False),
        sa.Column('archived_at', postgresql.TIMESTAMP(timezone=True), nullable=False), schema='india')
    # The previous API may remain running during an upgrade. Block its
    # legacy live-quote UPSERTs before they can overwrite a verified close.
    op.execute('''CREATE FUNCTION india.guard_index_official_close() RETURNS trigger AS $$
      BEGIN
        IF NEW.source <> 'NIFTY_INDICES_OFFICIAL' OR NEW.verified_at IS NULL THEN RETURN NULL; END IF;
        RETURN NEW;
      END; $$ LANGUAGE plpgsql''')
    op.execute('''CREATE TRIGGER index_official_close_only BEFORE INSERT OR UPDATE
      ON india.index_value_history FOR EACH ROW EXECUTE FUNCTION india.guard_index_official_close()''')


def downgrade():
    op.execute('DROP TRIGGER index_official_close_only ON india.index_value_history')
    op.execute('DROP FUNCTION india.guard_index_official_close()')
    op.drop_table('index_history_quarantine', schema='india')
    op.drop_table('index_membership_archive', schema='india')
    op.drop_table('index_quote_latest', schema='india')
    op.drop_column('index_value_history', 'verified_at', schema='india')
    op.drop_column('index_value_history', 'source', schema='india')
