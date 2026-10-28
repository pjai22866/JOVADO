"""Read-only, bounded stock-quote breadth, separate from completed EOD candles.

Only mapped members of the stored cash universe participate. Missing, old,
unmapped and invalid quotes are never counted as unchanged. Batch snapshots
are not a synchronised exchange-wide tick feed.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from threading import Lock, Thread
from time import monotonic

import httpx
from sqlalchemy import text

from app.db.base import SessionLocal
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.engines.data.upstox.auth import get_active_token
from app.engines.data.upstox.quotes import quote_timestamp
from app.services.home_market_sources import number
from app.services.home_movement import append_observation, movement_view
from app.services.home_live_projection import project_quotes, select_members, valid_quote
from app.services.market_data_freshness import INDIA_TIME

_lock = Lock()
_value = None
_updated = 0.0
_attempted = 0.0
_busy = False
_failure = None
_history = []
_movement = []
_movement_day = None
ACQUISITION_SECONDS = 15
CACHE_MAX_AGE_SECONDS = 45


def session_state(now):
    local = now.astimezone(INDIA_TIME)
    try:
        session = build_nse_capital_market_calendar(local.year).session_for(local.date())
    except ValueError:
        return local.date().isoformat(), False, 'Verified NSE calendar unavailable'
    return local.date().isoformat(), bool(session and session.opens_at <= local <= session.closes_at), None


def count_quotes(keys, quotes, now, *, universe, universe_date):
    day, opened, note = session_state(now)
    counts = dict(advances=0, declines=0, unchanged=0)
    stamps = []
    for key in set(keys):
        raw = quotes.get(key, {})
        price, change = number(raw.get('last_price')), number(raw.get('net_change'))
        stamp = quote_timestamp(raw.get('last_trade_time'))
        if (price is None or price <= 0 or change is None or price-change <= 0 or not stamp
            or stamp > now or stamp.astimezone(INDIA_TIME).date().isoformat() != day
            or (now-stamp).total_seconds() > 300):
            continue
        counts['advances' if change>0 else 'declines' if change<0 else 'unchanged'] += 1
        stamps.append(stamp)
    covered = sum(counts.values())
    return {**counts, 'status': 'READY' if covered and covered==universe else 'PARTIAL' if covered else 'UNAVAILABLE',
        'usable': bool(covered and opened and not note), 'session_date': day, 'is_market_open': opened,
        'covered': covered, 'universe': universe, 'mapped': len(set(keys)), 'excluded': universe-covered,
        'universe_date': str(universe_date), 'as_of': max(stamps).isoformat() if stamps else None,
        'oldest_quote_at': min(stamps).isoformat() if stamps else None,
        'checked_at': now.isoformat(), 'provider':'UPSTOX',
        'scope': 'Mapped stored cash stocks; quotes within five minutes, versus provider previous close. Not exchange-wide or tick-synchronised.',
        'reason': note or (None if covered else 'No valid current-session stock quotes available')}


def _collect():
    with SessionLocal() as db:
        token = get_active_token(db)
        if not token:
            raise ValueError('Upstox connection unavailable')
        headers = {'Authorization':f'Bearer {token.access_token}'}
        day = db.execute(text('SELECT MAX(date) FROM india.prices')).scalar()
        rows = db.execute(text('''SELECT DISTINCT p.symbol,s.upstox_instrument_key
            FROM india.prices p LEFT JOIN india.nse_symbols s USING(symbol)
            WHERE p.date=:day'''), {'day':day}).mappings().all()
        sector_meta={r['symbol']:dict(r) for r in db.execute(text(
            'SELECT symbol,sector,industry FROM india.sectors')).mappings().all()}
        rows=[{**dict(r),**{k:v for k,v in sector_meta.get(r['symbol'],{}).items() if k!='symbol'}} for r in rows]
        index_meta=[dict(r) for r in db.execute(text('''SELECT index_name,category,upstox_instrument_key
            FROM india.indices WHERE upstox_instrument_key IS NOT NULL''')).mappings().all()]
        if not any(r['index_name']=='India VIX' for r in index_meta):
            index_meta.append({'index_name':'India VIX','category':'Volatility','upstox_instrument_key':'NSE_INDEX|India VIX'})
        membership=[dict(r) for r in db.execute(text(
            'SELECT index_name,symbol FROM india.index_constituents')).mappings().all()]
    keys = sorted({r['upstox_instrument_key'] for r in rows if r['upstox_instrument_key']})
    all_keys=sorted(set(keys)|{r['upstox_instrument_key'] for r in index_meta})
    def batch(chunk):
        response = httpx.get('https://api.upstox.com/v2/market-quote/quotes',headers=headers,
            params={'instrument_key':','.join(chunk)},timeout=12)
        response.raise_for_status()
        return response.json().get('data',{}).values()
    from app.services.live_quote_bus import shared_quotes
    shared=shared_quotes(all_keys,headers)
    quotes,failed=({},0) if shared is None else (shared,0)
    if shared is None:
        # Max 500 per provider request; two concurrent requests, no per-stock calls.
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(batch,all_keys[i:i+400]) for i in range(0,len(all_keys),400)]
            for job in jobs:
                try:
                    for raw in job.result():
                        if raw.get('instrument_token'):
                            quotes[raw['instrument_token']] = raw
                except Exception:
                    failed += 1
    observed=datetime.now(timezone.utc)
    result=count_quotes(keys,quotes,observed,universe=len(rows),universe_date=day)
    if result['is_market_open'] and any(valid_quote(quotes.get(r['upstox_instrument_key'],{}),observed) for r in index_meta):
        result['usable']=True
        if not result['covered']:
            result['status']='PARTIAL'
    result['failed_batches']=failed
    from app.services.home_coverage import coverage_breakdown
    from app.services.live_quote_bus import retained_quotes
    result['_coverage_quotes']={**retained_quotes(keys),**quotes}
    result['coverage_detail']=coverage_breakdown(rows,result['_coverage_quotes'],observed)
    result['_projection_input']={'stocks':rows,'indices':index_meta,'membership':membership,'quotes':quotes}
    projected=project_quotes(rows,index_meta,membership,quotes,observed)
    try:
        from app.services.home_relative_volume import enrich_relative_volume
        enrich_relative_volume(projected['stocks'],observed)
        result['_volume_context']={r['symbol']:{k:v for k,v in r.items() if k.startswith('relative_volume')} for r in projected['stocks'] if 'relative_volume' in r}
    except Exception:
        result['_volume_context']={}
    from app.services.home_intelligence import enrich
    # Same shared quote projection feeds the contextual read. Heavy completed
    # delivery work is cached by the saved session, never calculated per tick.
    projected.update({k:v for k,v in result.items() if not k.startswith('_')})
    try:
        for stock in projected['stocks']:stock.update(result.get('_volume_context',{}).get(stock['symbol'],{}))
        result['_intelligence']=enrich(projected)['intelligence']
    except Exception:
        result['_intelligence']=None
    return result


def _refresh():
    global _value, _updated, _busy, _failure, _history, _movement, _movement_day
    try:
        value=_collect()
        restored=None
        if value.get('usable') and _movement_day!=value.get('session_date'):
            try:
                from app.services.live_market_history import restore_observations
                restored=restore_observations(value['session_date'])
            except Exception: pass
        with _lock:
            _value, _updated, _failure=value,monotonic(),None
            if value.get('usable') and value.get('_projection_input'):
                if _movement_day != value.get('session_date'):
                    _movement, _movement_day = restored[1] if restored else [], value.get('session_date')
                    _history=restored[0] if restored else []
                raw = value['_projection_input']
                projected = project_quotes(raw['stocks'],raw['indices'],raw['membership'],raw['quotes'],datetime.now(timezone.utc))
                _movement = append_observation(_movement, projected)
            if value.get('usable') and value.get('covered'):
                if _history and _history[-1].get('session_date')!=value.get('session_date'):
                    _history=[]
                active=value['advances']+value['declines']
                _history.append({k:value.get(k) for k in ('session_date','advances','declines','unchanged','covered','universe')})
                _history[-1].update(as_of=value['checked_at'],quote_as_of=value['as_of'],
                    advancing_share=round(value['advances']/active*100,3) if active else None,
                    ad_ratio=round(value['advances']/value['declines'],3) if value['declines'] else None)
                _history=_history[-1500:]
    except Exception:
        # Never emit credentials or mark a retained prior snapshot as fresh.
        with _lock:
            _updated=0.0
            _failure='Stock quote acquisition failed; check the Upstox connection in Data Health.'
    finally:
        with _lock:
            _busy=False


def breadth_snapshot():
    global _busy, _attempted
    now=datetime.now(timezone.utc)
    day,opened,note=session_state(now)
    with _lock:
        if opened and not _busy and monotonic()-_attempted>ACQUISITION_SECONDS:
            _busy=True
            _attempted=monotonic()
            Thread(target=_refresh,daemon=True,name='home-breadth').start()
        # The immutable acquisition input is read only while this lock is
        # held. Do not copy thousands of raw quotes on every browser poll.
        result=deepcopy({k:v for k,v in _value.items() if not k.startswith('_')}) if _value else {'status':'UNAVAILABLE' if _failure and opened else 'WARMING' if opened else 'CLOSED','reason':note or _failure,'covered':0}
        private=(_value or {}).get('_projection_input')
        volume_context=(_value or {}).get('_volume_context',{})
        intel=deepcopy((_value or {}).get('_intelligence'))
        current=bool(_updated and monotonic()-_updated<=CACHE_MAX_AGE_SECONDS and result.get('session_date')==day)
        result.update(usable=bool(current and opened and result.get('usable')),is_market_open=opened,
            refreshing=_busy,cache_status='READY' if current else 'STALE' if _value else 'WARMING' if opened else 'CLOSED')
        if _failure:
            result['last_error']=_failure
        result.update(acquisition_seconds=ACQUISITION_SECONDS,poll_seconds=5,
            snapshot_scope='Shared streaming snapshots with bounded REST fallback; quotes are timestamped individually.',
            history=[])
        if result['usable'] and private:
            # Revalidate every retained last-trade time at response time too;
            # a five-minute-old quote cannot stay current due to cache polling.
            projection=project_quotes(private['stocks'],private['indices'],private['membership'],private['quotes'],now)
            valid_keys=[r['upstox_instrument_key'] for r in private['stocks'] if r.get('upstox_instrument_key')]
            counts=count_quotes(valid_keys,private['quotes'],now,universe=result['universe'],universe_date=result['universe_date'])
            result.update({k:counts[k] for k in ('advances','declines','unchanged','covered','excluded','as_of','oldest_quote_at','status','usable')})
            from app.services.home_coverage import coverage_breakdown
            result['coverage_detail']=coverage_breakdown(private['stocks'],(_value or {}).get('_coverage_quotes',private['quotes']),now)
            for stock in projection["stocks"]:
                stock.update(volume_context.get(stock["symbol"],{}))
            result.update(projection)
            result['intelligence']=intel
            result["movement"] = movement_view(_movement if _movement_day == day else [], projection["indices"], projection["sectors"]["all"])
            valid_indices=[r for r in result['indices'] if r['status']=='SNAPSHOT']
            if valid_indices:
                # Index quotes can remain useful when the stock batch fails.
                # The separate covered count still prevents fabricated breadth.
                result['usable']=True
                if not result['covered']:
                    result['status']='PARTIAL'
                    result['as_of']=max(r['as_of'] for r in valid_indices)
            history=[r for r in _history if r.get('session_date')==day]
            # Keep actual observations only; bound response size without
            # inventing any pre-page-load or interpolated historical points.
            step=max(1,len(history)//120)
            result['history']=deepcopy(history[::step][-120:])
            if history and (not result['history'] or result['history'][-1]['as_of']!=history[-1]['as_of']):
                result['history'].append(deepcopy(history[-1]))
        else:
            result.update(movement=None,indices=[],stocks=[],stock_map={},heatmap=[],
                sectors={'benchmark_name':'Nifty 50','benchmark_change_pct':None,'as_of':None,'all':[],'leaders':[],'laggards':[],
                    'scope':'Current-session sector comparisons unavailable; no completed-data fallback.'})
            if not opened:
                result['status']='CLOSED'
        from app.services.live_market_collector import runtime_status
        result['collector']=runtime_status()
        from app.services.home_focus import build_focus
        result['focus']=build_focus(result,now)
        return result


def live_index_members(index_name):
    snapshot=breadth_snapshot()
    with _lock:
        membership=deepcopy((_value or {}).get('_projection_input',{}).get('membership',[]))
    return select_members(snapshot,index_name,membership)
