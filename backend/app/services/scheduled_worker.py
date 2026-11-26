"""Crash-safe cross-process locks, released by PostgreSQL on disconnect."""
import argparse
import runpy
import sys
from sqlalchemy import text
from app.db.base import engine

JOBS={
    'nifty-nr':(71840313,'app.services.nifty_nr_alerts'),
    'nifty-15m':(71840312,'app.services.nifty_quarter_pulse'),
    'seasonality-plan':(71840311,'app.services.seasonality_plan_worker'),
    'daily-closing':(71840309,'app.services.daily_closing_auto'),
    'gcd-monthly':(71840310,'app.services.gcd_monthly_performance'),
    'morning':(71840301,'app.services.market_pulse_morning'),
    'weekly':(71840302,'app.services.market_reports'),
    'monthly':(71840303,'app.engines.data.jobs.refresh_monthly_returns'),
    'fno':(71840304,'app.engines.data.jobs.upstox_fno_candles'),
    'opening':(71840305,'app.services.opening_pulse'),
    'hourly-pulse':(71840306,'app.services.hourly_pulse'),
    'delivery-radar':(71840308,'app.services.delivery_radar_delivery'),
    'home-market-map':(71840307,'app.services.home_market_map'),
}


def run_job(name, arguments=()):
    key,module=JOBS[name]
    with engine.connect() as connection:
        if not connection.execute(text('SELECT pg_try_advisory_lock(:key)'),{'key':key}).scalar():
            return {'status':'ALREADY_RUNNING','job':name}
        old=sys.argv
        try:
            sys.argv=[module,*arguments]
            runpy.run_module(module,run_name='__main__')
            return {'status':'COMPLETED','job':name}
        finally:
            sys.argv=old
            connection.execute(text('SELECT pg_advisory_unlock(:key)'),{'key':key})


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('job',choices=JOBS)
    args,remaining=parser.parse_known_args()
    print(run_job(args.job,remaining))
