"""Explain observed participation, keeping live pressure and dated delivery separate."""
from copy import deepcopy
from datetime import datetime,timezone
from threading import Lock
from sqlalchemy import text
from app.db.base import SessionLocal
from app.services.market_data_freshness import INDIA_TIME

_lock=Lock()
_build_lock=Lock()
_context={}
_context_key=None
_watch={}
_watch_day=None
_events=[]


def completed_context():
    # Overview and the live projection share one completed-indicator build.
    with _build_lock:return _completed_context()


def _completed_context():
    """Shared Seasonality adapter: same 40-session delivery/OBV calculation.

    Bounded to 150 most-traded saved stocks plus the personal watchlist. Cache
    is keyed to the actual cash session; no indicator calculation on ticks.
    """
    global _context_key,_context
    with SessionLocal() as db:
        day=db.execute(text('SELECT max(date) FROM india.prices')).scalar()
        watched=list(db.execute(text('SELECT symbol FROM india.manual_watchlist_items ORDER BY symbol')).scalars())
        key=(str(day),tuple(watched))
        with _lock:
            if _context_key==key:return deepcopy(_context),watched
        symbols=list(db.execute(text('''SELECT symbol FROM india.prices WHERE date=:day
            AND close>=20 AND close*volume>=10000000 ORDER BY close*volume DESC LIMIT 150'''),{'day':day}).scalars())
        fallback=[dict(r) for r in db.execute(text('''SELECT symbol,date,deliv_state,obv_trend FROM india.scan_hub_symbol_context
            WHERE date=:day'''),{'day':day}).mappings()]
    from app.engines.research.seasonality import _load_candidate_price_context
    canonical=_load_candidate_price_context(sorted(set(symbols+watched)))
    result={r['symbol']:{'as_of':str(r['date']),'delivery':r['deliv_state'],'obv':r['obv_trend'],
        'observation':None,'scope':'Same-day saved scanner context; full shared participation read not computed for this symbol.'} for r in fallback}
    for symbol,row in canonical.items():
        d=row.get('delivery',{})
        if str(row.get('price',{}).get('data_as_of'))!=str(day):continue
        result[symbol]={'as_of':str(day),'delivery_as_of':d.get('data_as_of'),
            'delivery':d.get('baseline_trend'),'obv':d.get('obv',{}).get('trend'),
            'observation':d.get('participation',{}).get('observation') if d.get('status')=='READY' else None,
            'dry_up':d.get('volume',{}).get('dry_up',{}).get('is_active',False),
            'scope':'Shared Seasonality delivery snapshot; 40 completed sessions. Dated evidence, not live institutional flow.'}
    with _lock:
        _context_key=key;_context=result
    return deepcopy(result),watched


def classify_pressure(row,daily, *, closing=False):
    checks=[];missing=[]
    if closing:
        observation=(daily or {}).get('observation')
        lane='ACCUMULATION_WATCH' if observation in ('ACCUMULATION_CONFIRMED','POTENTIAL_ACCUMULATION') else 'DISTRIBUTION_WATCH' if observation in ('DISTRIBUTION_WARNING','RALLY_WITHOUT_PARTICIPATION') else 'QUIET_BASE' if (daily or {}).get('dry_up') else 'NEUTRAL'
        return {'state':lane,'checks':[], 'missing':[], 'reasons':[observation.replace('_',' ').lower()] if observation else ['Shared completed participation evidence incomplete.']}
    for key,label in [('above_vwap','VWAP'),('vs_nifty_pp','relative Nifty'),('relative_volume','same-time volume')]:
        if row.get(key) is None:missing.append(label)
    positive=row.get('change_pct') is not None and row['change_pct']>0 and row.get('above_vwap') is True and (row.get('vs_nifty_pp') or 0)>0
    negative=row.get('change_pct') is not None and row['change_pct']<0 and row.get('above_vwap') is False and row.get('vs_nifty_pp') is not None and row['vs_nifty_pp']<0
    busy=row.get('relative_volume') is not None and row['relative_volume']>=1.5
    if positive:checks.extend(['Above VWAP','Leading Nifty'])
    if negative:checks.extend(['Below VWAP','Trailing Nifty'])
    if busy:checks.append('Same-time volume ≥1.5×')
    observation=(daily or {}).get('observation')
    bullish=observation in ('ACCUMULATION_CONFIRMED','POTENTIAL_ACCUMULATION')
    bearish=observation in ('DISTRIBUTION_WARNING','RALLY_WITHOUT_PARTICIPATION')
    if positive and busy:state='CONFLICT' if bearish else 'ACCUMULATION_WATCH' if bullish else 'BUYING_PRESSURE'
    elif negative and busy:state='CONFLICT' if bullish else 'DISTRIBUTION_WATCH' if bearish else 'SELLING_PRESSURE'
    elif (daily or {}).get('dry_up') and row.get('relative_volume') is not None and row['relative_volume']<=.7:state='QUIET_BASE'
    else:state='NEUTRAL'
    reasons=checks[:]
    if observation:reasons.append(f"Completed {daily['as_of']}: {observation.replace('_',' ').lower()}")
    if missing:reasons.append('Missing '+', '.join(missing))
    return {'state':state,'checks':checks,'missing':missing,'reasons':reasons}


def watch_transitions(rows,watched,now):
    """Two distinct provider observations confirm a transition; reset on gaps/day."""
    global _watch,_watch_day,_events
    day=now.astimezone(INDIA_TIME).date().isoformat()
    if _watch_day!=day:_watch={};_events=[];_watch_day=day
    for row in rows:
        if row['symbol'] not in watched:continue
        symbol=row['symbol'];stamp=row.get('as_of');previous=_watch.get(symbol,{})
        if not stamp or stamp==previous.get('stamp'):continue
        state=row['pressure']['state'];signature=(state,row.get('above_vwap'))
        gap=now.timestamp()-previous.get('time',now.timestamp())
        count=previous.get('count',0)+1 if signature==previous.get('observed') and 0<gap<=90 else 1
        confirmed=previous.get('confirmed') if 0<=gap<=90 else None
        if count>=2:
            if confirmed is not None and confirmed!=signature and (confirmed[0]!=state or confirmed[1] is not None and signature[1] is not None):
                same_state=confirmed[0]==state
                _events.append({'symbol':symbol,'as_of':stamp,
                    'from':('ABOVE_VWAP' if confirmed[1] else 'BELOW_VWAP') if same_state else confirmed[0],
                    'to':('ABOVE_VWAP' if signature[1] else 'BELOW_VWAP') if same_state else state,
                    'above_vwap':row.get('above_vwap'),'reason':'; '.join(row['pressure']['reasons'][:3])})
            confirmed=signature
        _watch[symbol]={'stamp':stamp,'time':now.timestamp(),'observed':signature,'count':count,'confirmed':confirmed}
    _events=[r for r in _events if 0<=(now-datetime.fromisoformat(r['as_of'])).total_seconds()<=600][-50:]
    return deepcopy(_events)


def intelligence(snapshot,context,watched,now=None):
    now=now or datetime.now(timezone.utc)
    closing=snapshot.get('mode')=='CLOSING'
    rows=[]
    for raw in snapshot.get('stocks',[]):
        if not closing:
            try:
                if not 0<=(now-datetime.fromisoformat(raw['as_of'])).total_seconds()<=300:continue
            except (ValueError,TypeError,KeyError):continue
        daily=context.get(raw['symbol'])
        # Only the actual newest completed session may support an intraday read.
        expected=snapshot.get('universe_date') if not closing else snapshot.get('session_date')
        if daily and str(daily.get('as_of'))!=str(expected):daily=None
        row={k:raw.get(k) for k in ('symbol','price','change_pct','as_of','sector','industry','relative_volume','vs_nifty_pp','above_vwap','turnover_proxy')}
        row['daily']=daily;row['pressure']=classify_pressure(raw,daily,closing=closing)
        rows.append(row)
    liquid=[r for r in rows if (r.get('turnover_proxy') or 0)>=10000000]
    lanes={key:[] for key in ('ACCUMULATION_WATCH','DISTRIBUTION_WATCH','BUYING_PRESSURE','SELLING_PRESSURE','QUIET_BASE','CONFLICT')}
    for row in sorted(liquid,key=lambda r:(-len(r['pressure']['checks']),-(r.get('relative_volume') or 0),-(r.get('turnover_proxy') or 0))):
        lane=row['pressure']['state']
        if lane in lanes:lanes[lane].append(row)
    interest=sorted((r for r in liquid if r.get('relative_volume') is not None and r['relative_volume']>=1.5),key=lambda r:(-r['relative_volume'],-(r.get('turnover_proxy') or 0)))[:12]
    watch_rows=[r for r in rows if r['symbol'] in watched]
    events=[] if closing else watch_transitions(rows,watched,now)
    conflicts=[]
    if sum(r.get('relative_volume') is not None for r in liquid)<len(liquid)/2:conflicts.append('Same-time volume coverage is partial; missing history is not normal volume.')
    if snapshot.get('covered',0)<snapshot.get('universe',0):conflicts.append(f"Covered {snapshot.get('covered',0)}/{snapshot.get('universe',0)} stored stocks; this is not exchange-wide breadth.")
    if not closing and not any(r.get('name')=='India VIX' and r.get('price') for r in snapshot.get('indices',[])):conflicts.append('Current India VIX is unavailable.')
    if lanes['CONFLICT']:conflicts.append(f"{len(lanes['CONFLICT'])} liquid stocks have conflicting live pressure and completed participation.")
    return {'as_of':snapshot.get('as_of'),'mode':'CLOSING' if closing else 'CURRENT',
        'lanes':{k:{'count':len(v),'rows':v[:12]} for k,v in lanes.items()},'interest':interest,
        'watchlist':watch_rows,'watchlist_changes':events,'risks':conflicts[:5],
        'coverage':{'stocks':len(rows),'liquid':len(liquid),'volume':sum(r.get('relative_volume') is not None for r in liquid),
            'daily_context':sum(bool(r.get('daily')) for r in rows),'canonical_participation':sum(bool((r.get('daily') or {}).get('observation')) for r in rows)},
        'scope':'Observed pressure, not identification of institutional owners or a probability. Live VWAP/relative strength and ≥1.5× same-time volume; dated shared delivery/OBV is separate. ₹1 Cr price×volume ranking proxy. First 12 per lane; missing evidence cannot pass a check.'}


def enrich(snapshot):
    context,watched=completed_context()
    value=intelligence(snapshot,context,watched)
    snapshot['intelligence']=value
    return snapshot
