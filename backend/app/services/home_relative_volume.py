"""Minute-aligned volume context from complete stored Upstox minute sessions.

Not daily-average RVOL. Missing minute history is unavailable, never zero.
"""
from datetime import datetime, timedelta
from threading import Lock
from math import isfinite
from sqlalchemy import text, bindparam
from app.db.base import SessionLocal
from app.services.market_data_freshness import INDIA_TIME
_lock=Lock()
_cache={}


def volume_ratio(current, sessions):
    values=[float(v) for v in sessions if v is not None and isfinite(float(v)) and float(v)>0][-20:]
    if len(values)<5 or current is None or not isfinite(current) or current<0: return None
    return round(current/(sum(values)/len(values)),2)


def enrich_relative_volume(stocks, now):
    local=now.astimezone(INDIA_TIME)
    # Current provider volume can include part of this minute. Historical
    # cumulative volume is through its end, a conservative <=60-second offset.
    minutes=min(375,max(0,local.hour*60+local.minute-(9*60+15)+1))
    if minutes<15: return
    candidates=sorted((r for r in stocks if (r.get('turnover_proxy') or 0)>=10000000 and r.get('as_of') and datetime.fromisoformat(r['as_of']).astimezone(INDIA_TIME).replace(second=0,microsecond=0)==local.replace(second=0,microsecond=0)
        and datetime.fromisoformat(r.get('volume_as_of') or r['as_of']).astimezone(INDIA_TIME).replace(second=0,microsecond=0)==local.replace(second=0,microsecond=0)),key=lambda r:-r['turnover_proxy'])[:300]
    if not candidates:return
    symbols=tuple(sorted(r['symbol'] for r in candidates))
    key=(local.date(),minutes,symbols)
    with _lock: baseline=_cache.get(key)
    if baseline is None:
        query=text('''WITH grouped AS (
          SELECT symbol,(ts AT TIME ZONE 'Asia/Kolkata')::date d,
                 SUM(volume) volume,COUNT(*) bars,COUNT(volume) volume_bars
          FROM india.intraday_candles
          WHERE timeframe='1minute' AND source='upstox_v3' AND symbol IN :symbols
            AND ts>=:start AND ts<:end AND volume>=0
            AND (ts AT TIME ZONE 'Asia/Kolkata')::time>=TIME '09:15'
            AND (EXTRACT(HOUR FROM ts AT TIME ZONE 'Asia/Kolkata')*60+
                 EXTRACT(MINUTE FROM ts AT TIME ZONE 'Asia/Kolkata'))<:cutoff
          GROUP BY symbol,(ts AT TIME ZONE 'Asia/Kolkata')::date
        ) SELECT symbol,d,volume FROM grouped WHERE bars=:minutes AND volume_bars=:minutes ORDER BY d''').bindparams(bindparam('symbols',expanding=True))
        with SessionLocal() as db:
            db.execute(text("SET LOCAL statement_timeout = 1500"))
            rows=db.execute(query,{'symbols':symbols,'start':local.replace(hour=0,minute=0,second=0,microsecond=0)-timedelta(days=45),
                'end':local.replace(hour=0,minute=0,second=0,microsecond=0),'cutoff':555+minutes,'minutes':minutes}).mappings().all()
        baseline={}
        for r in rows:baseline.setdefault(r['symbol'],[]).append(float(r['volume']))
        with _lock:_cache.clear();_cache[key]=baseline
    for r in candidates:
        samples=baseline.get(r['symbol'],[])[-20:]
        r['relative_volume']=volume_ratio(r.get('volume'),samples)
        r['relative_volume_sessions']=len(samples)
        r['relative_volume_scope']='Current cumulative volume / mean historical cumulative volume through this minute; up to 60s alignment offset. Minimum 5 complete stored sessions, latest 20 within 45 days; top 300 by estimated traded value only.'
