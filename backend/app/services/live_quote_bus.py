"""Bounded shared Upstox quote cache. Provider times are never replaced by receipt time."""
from copy import deepcopy
from datetime import datetime, timezone
from math import isfinite
from threading import RLock
from time import monotonic
import httpx

_lock=RLock()
_quotes={}
_attempts={}
_enabled=False
_status={'state':'OFF','connected':False,'messages':0,'subscriptions':0}
MAX_KEYS=5000
QUOTE_FIELDS=frozenset(('instrument_token','last_price','net_change','last_trade_time','timestamp',
    'ohlc','volume','average_price','oi','_transport','_volume_as_of','_vwap_as_of','_oi_as_of'))


def number(value):
    try:
        result=float(value)
        return result if isfinite(result) else None
    except (ValueError,TypeError): return None


def normalise_feed(key, feed, event_time):
    """V3 LTPC/full payload to existing full-quote shape, preserving absent fields."""
    full=feed.get('fullFeed',{})
    body=full.get('marketFF') or full.get('indexFF') or {}
    ltpc=body.get('ltpc') or feed.get('ltpc') or {}
    price,close=number(ltpc.get('ltp')),number(ltpc.get('cp'))
    from app.engines.data.upstox.quotes import quote_timestamp
    stamp=quote_timestamp(ltpc.get('ltt'))
    event=quote_timestamp(event_time)
    if not stamp or not event or price is None or price<=0 or close is None or close<=0:
        return None
    if stamp>event or (event-stamp).total_seconds()>300: return None
    row={'instrument_token':key,'last_price':price,'net_change':price-close,
         'last_trade_time':stamp.isoformat(),'timestamp':event.isoformat(),'_transport':'STREAM'}
    daily=next((r for r in body.get('marketOHLC',{}).get('ohlc',[]) if r.get('interval')=='1d'),None)
    if daily:
        row['ohlc']={k:number(daily.get(k)) for k in ('open','high','low')}
        row['ohlc']['close']=close
    for source,target in [('vtt','volume'),('atp','average_price'),('oi','oi')]:
        value=number(body.get(source))
        if value is not None and value>=0:
            row[target]=value
    if 'volume' in row: row['_volume_as_of']=event.isoformat()
    if 'oi' in row: row['_oi_as_of']=event.isoformat()
    if 'average_price' in row: row['_vwap_as_of']=event.isoformat()
    return row


def enable(value=True):
    global _enabled
    _enabled=value


def set_status(**values):
    with _lock: _status.update(values)


def status():
    with _lock: return deepcopy({**_status,'enabled':_enabled,'cached_keys':len(_quotes)})


def put(rows, *, received=None):
    received=received or datetime.now(timezone.utc)
    from app.engines.data.upstox.quotes import quote_timestamp
    with _lock:
        for key,row in rows.items():
            row={k:v for k,v in row.items() if k in QUOTE_FIELDS}
            stamp=quote_timestamp(row.get('last_trade_time'))
            if not stamp or stamp>received: continue
            prior=_quotes.get(key,{})
            old=quote_timestamp(prior.get('last_trade_time'))
            if old and stamp<old: continue
            if old and old.date()!=stamp.date(): prior={}
            # A new LTPC message must not silently freshen an older volume/OI.
            _quotes[key]={**prior,**row}
        if len(_quotes)>MAX_KEYS:
            for key in list(_quotes)[:len(_quotes)-MAX_KEYS]: _quotes.pop(key,None)


def read(keys, *, now=None):
    now=now or datetime.now(timezone.utc)
    from app.engines.data.upstox.quotes import quote_timestamp
    with _lock:
        return {key:deepcopy(_quotes[key]) for key in keys if key in _quotes
                and (stamp:=quote_timestamp(_quotes[key].get('last_trade_time')))
                and 0<=(now-stamp).total_seconds()<=300}


def retained_quotes(keys):
    """For exclusion diagnostics only. Callers still validate provider dates."""
    with _lock:return {key:deepcopy(_quotes[key]) for key in keys if key in _quotes}


def shared_quotes(keys,headers, *, rest_seconds=60):
    """One cache per API process; REST snapshot fallback at most once/min/key."""
    if not _enabled: return None
    from app.engines.data.upstox.quotes import quote_timestamp
    now=datetime.now(timezone.utc)
    keys=sorted(set(keys))
    stream=read(keys,now=now)
    tick=monotonic()
    # Streaming price alone is insufficient for full-volume/VWAP panels: seed
    # a full REST record and refresh missing full fields at the same bounded rate.
    with _lock:
        wanted=[k for k in keys if (k not in stream or stream[k].get('_transport')!='STREAM'
                or k.startswith('NSE_EQ|') and (not quote_timestamp(stream[k].get('_volume_as_of'))
                    or (now-quote_timestamp(stream[k]['_volume_as_of'])).total_seconds()>60))
                and tick-_attempts.get(k,-1e9)>=rest_seconds]
        for key in wanted: _attempts[key]=tick
    for i in range(0,len(wanted),400):
        try:
            response=httpx.get('https://api.upstox.com/v2/market-quote/quotes',
                headers=headers,params={'instrument_key':','.join(wanted[i:i+400])},timeout=10)
            response.raise_for_status()
            rows={r['instrument_token']:{**r,'_transport':'REST',
                '_volume_as_of':r.get('timestamp') or r.get('last_trade_time'),
                '_vwap_as_of':r.get('timestamp') or r.get('last_trade_time'),
                '_oi_as_of':r.get('timestamp') or r.get('last_trade_time')}
                for r in response.json().get('data',{}).values() if r.get('instrument_token')}
            put(rows)
        except Exception: pass  # Existing quote time is retained; no fake freshness.
    return read(keys)
