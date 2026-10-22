"""Keep provisional current/future months out of seasonal history."""
from alembic import op

revision = "f6b8d0e2a456"
down_revision = "e5a7c9d1f345"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""INSERT INTO india.index_data_recovery_audit(scope,payload,updated_at)
        SELECT 'partial-month:'||symbol||':'||year||':'||month,
            to_jsonb(m)||jsonb_build_object('status','INCOMPLETE_MONTH_EXCLUDED'),CURRENT_TIMESTAMP
        FROM india.monthly_returns m
        WHERE make_date(year,month,1)>=date_trunc('month',CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date
        ON CONFLICT(scope) DO NOTHING""")
    op.execute("""DELETE FROM india.monthly_returns
        WHERE make_date(year,month,1)>=date_trunc('month',CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date""")
    op.execute("""CREATE FUNCTION india.guard_completed_monthly_return() RETURNS trigger AS $$
        BEGIN
          IF make_date(NEW.year,NEW.month,1)>=date_trunc('month',CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date
          THEN RETURN NULL; END IF;
          RETURN NEW;
        END; $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER monthly_completed_only BEFORE INSERT OR UPDATE ON india.monthly_returns
        FOR EACH ROW EXECUTE FUNCTION india.guard_completed_monthly_return()""")


def downgrade():
    op.execute('DROP TRIGGER monthly_completed_only ON india.monthly_returns')
    op.execute('DROP FUNCTION india.guard_completed_monthly_return()')
