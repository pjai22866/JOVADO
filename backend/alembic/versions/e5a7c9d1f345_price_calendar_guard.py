"""Recoverable quarantine and ingestion guard for declared NSE holidays."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e5a7c9d1f345"
down_revision = "d4f6b8c0e234"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("rejected_market_dates",
        sa.Column("date", sa.Date(), primary_key=True), sa.Column("source_ref", sa.String(), nullable=False), schema="india")
    op.execute("""INSERT INTO india.rejected_market_dates(date,source_ref)
        SELECT d::date,'https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf'
        FROM unnest(ARRAY['2026-01-26','2026-03-03','2026-03-26','2026-03-31','2026-04-03',
          '2026-04-14','2026-05-01','2026-05-28','2026-06-26','2026-09-14','2026-10-02',
          '2026-10-20','2026-11-10','2026-11-24','2026-12-25']) d""")
    op.execute("""INSERT INTO india.rejected_market_dates VALUES
        ('2026-01-15','https://nsearchives.nseindia.com/content/circulars/CMTR72260.pdf')""")
    op.create_table("price_calendar_quarantine",
        sa.Column("symbol", sa.String(), primary_key=True), sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False), sa.Column("reason", sa.String(), nullable=False),
        sa.Column("quarantined_at", postgresql.TIMESTAMP(timezone=True), nullable=False), schema="india")
    op.execute("""CREATE FUNCTION india.guard_price_calendar() RETURNS trigger AS $$
        BEGIN
          IF EXISTS(SELECT 1 FROM india.rejected_market_dates d WHERE d.date=NEW.date) THEN RETURN NULL; END IF;
          RETURN NEW;
        END; $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER price_declared_holiday_guard BEFORE INSERT OR UPDATE ON india.prices
        FOR EACH ROW EXECUTE FUNCTION india.guard_price_calendar()""")


def downgrade():
    op.execute('DROP TRIGGER price_declared_holiday_guard ON india.prices')
    op.execute('DROP FUNCTION india.guard_price_calendar()')
    op.drop_table('price_calendar_quarantine', schema='india')
    op.drop_table('rejected_market_dates', schema='india')
