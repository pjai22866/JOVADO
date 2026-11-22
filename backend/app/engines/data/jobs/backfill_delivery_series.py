"""Backfill dated settlement series from validated official NSE archives only.

Does not alter prices, quantities, alert schedules or historical cycle outcomes.
A current symbol-master series is never copied into historical observations.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import csv,io
from pathlib import Path
import pandas as pd
from sqlalchemy import text
from app.db.base import engine
from app.domains.technical_screener.delivery import regular_delivery_dates
from app.engines.data.jobs.refresh_nse_eod_prices import (
    _archive_root, _download_csv, _archive_verified_raw, parse_nse_eod_csv,
    NseEodValidationError,
)


def verified_series_rows(raw: str, expected: date):
    parsed = list(csv.DictReader(io.StringIO(raw)))
    if not parsed:
        raise NseEodValidationError('Empty settlement-series archive')
    for row in parsed:
        fields = {str(k).strip().upper():str(v).strip() for k,v in row.items() if k}
        dated = fields.get('DATE1') or fields.get('DATE') or fields.get('TRADE_DATE')
        if not dated or pd.Timestamp(dated).date() != expected:
            raise NseEodValidationError('Settlement-series archive date does not match requested session')
        if not fields.get('SERIES'):
            raise NseEodValidationError('Missing official settlement series')
    return parse_nse_eod_csv(raw)


def backfill_delivery_series(as_of=None, sessions=21, download_missing=True):
    with engine.connect() as c:
        as_of=as_of or c.execute(text('SELECT MAX(date) FROM india.prices')).scalar()
    dates=[*regular_delivery_dates(as_of),as_of][-sessions:]
    def fetch(day):
        path=_archive_root()/f'nse-full-bhavcopy-{day.isoformat()}.csv'
        try:
            raw=path.read_text() if path.exists() else _download_csv(day) if download_missing else None
            if raw is None:
                return day,None,'Official dated archive unavailable'
            rows=verified_series_rows(raw,day)
            if not path.exists():_archive_verified_raw(day,raw)
            return day,rows,None
        except Exception as exc:
            return day,None,f'{type(exc).__name__}: {str(exc)[:200]}'
    results=[]
    with ThreadPoolExecutor(max_workers=4) as pool:
        downloads=list(pool.map(fetch,dates))
    for day,rows,error in downloads:
        if error:
            results.append({'session':str(day),'status':'PENDING','reason':error});continue
        # Join by both instrument and date. Leave absent local history absent.
        with engine.begin() as c:
            c.execute(text('''UPDATE india.prices SET series=:series
                WHERE symbol=:symbol AND date=:day AND series IS DISTINCT FROM :series'''),
                [{'symbol':r.symbol,'day':day,'series':r.series} for r in rows])
        results.append({'session':str(day),'status':'READY','official_rows':len(rows)})
    return {'as_of':str(as_of),'sessions':results,'ready':sum(r['status']=='READY' for r in results),'pending':sum(r['status']=='PENDING' for r in results)}

if __name__=='__main__':
    import json
    print(json.dumps(backfill_delivery_series(),default=str),flush=True)
