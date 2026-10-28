"""Actual provider bars and observed market samples; bounded, batched persistence."""
from datetime import datetime, timezone
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from app.db.base import SessionLocal,engine
from app.db.models.intraday_candle import IntradayCandle
from app.services.market_data_freshness import INDIA_TIME


def valid_closed_bar(bar, observed):
    try:
        stamp=datetime.fromtimestamp(int(bar['ts'])/1000,timezone.utc)
        values=[float(bar[k]) for k in ('open','high','low','close','vol')]
        from math import isfinite
        local=stamp.astimezone(INDIA_TIME)
        return (bar.get('interval')=='I1' and all(isfinite(v) for v in values)
            and min(values[:4])>0 and values[4]>=0 and values[2]<=min(values[0],values[3])<=max(values[0],values[3])<=values[1]
            and stamp.second==0 and 0<=(observed-stamp).total_seconds()-60<=300
            and 555<=local.hour*60+local.minute<930)
    except (KeyError,ValueError,TypeError,OverflowError): return False


def save_bars(rows):
    if not rows: return 0
    count=0
    with engine.begin() as db:
        db.execute(text('SET LOCAL statement_timeout = 2500'))
        for i in range(0,len(rows),400):
            statement=insert(IntradayCandle).values(rows[i:i+400]).on_conflict_do_nothing(index_elements=['symbol','timeframe','ts']).returning(IntradayCandle.symbol)
            count+=len(db.execute(statement).all())
    return count


def write_state(key,payload, db=None):
    if db is None:
        with engine.begin() as con: return write_state(key,payload,con)
    import json
    db.execute(text('''INSERT INTO india.live_collector_state(key,payload,updated_at)
        VALUES(:key,CAST(:payload AS jsonb),now()) ON CONFLICT(key) DO UPDATE SET
        payload=EXCLUDED.payload,updated_at=EXCLUDED.updated_at'''),{'key':key,'payload':json.dumps(payload,default=str)})


def read_state(key):
    with SessionLocal() as db:
        return db.execute(text('SELECT payload FROM india.live_collector_state WHERE key=:key'),{'key':key}).scalar() or {}


def persist_observation(snapshot, now=None):
    if not snapshot.get('usable'): return
    now=now or datetime.now(timezone.utc)
    payload={'indices':[{k:r.get(k) for k in ('name','price','as_of')} for r in snapshot.get('indices',[]) if r.get('price') is not None],
        'breadth':{k:snapshot.get(k) for k in ('as_of','advances','declines','unchanged','covered','universe')}}
    import json
    with engine.begin() as db:
        db.execute(text('''INSERT INTO india.live_market_observations(session_date,bucket,observed_at,payload)
            VALUES(:day,:bucket,:observed,CAST(:payload AS jsonb)) ON CONFLICT(bucket) DO UPDATE SET
            observed_at=EXCLUDED.observed_at,payload=EXCLUDED.payload'''),
            {'day':snapshot['session_date'],'bucket':now.replace(second=0,microsecond=0),
             'observed':now,'payload':json.dumps(payload,default=str)})


def restore_observations(day):
    with SessionLocal() as db:
        rows=db.execute(text('''SELECT observed_at,payload FROM india.live_market_observations
            WHERE session_date=:day ORDER BY bucket DESC LIMIT 400'''),{'day':day}).mappings().all()
    history,movement=[],[]
    for row in reversed(rows):
        p=row['payload'];breadth=p['breadth'];active=(breadth.get('advances') or 0)+(breadth.get('declines') or 0)
        if active:
            history.append({**breadth,'session_date':str(day),'as_of':row['observed_at'].isoformat(),
                'advancing_share':round(breadth['advances']/active*100,3)})
        movement.append({r['name']:{'as_of':r['as_of'],'price':r['price']} for r in p['indices'] if r.get('as_of')})
    return history,movement
