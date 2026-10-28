"""Compact research context from already validated observations; no trade call."""
from datetime import datetime,timezone
from app.engines.data.upstox.quotes import quote_timestamp
from app.services.market_data_freshness import INDIA_TIME


def build_focus(snapshot, now=None):
    now=now or datetime.now(timezone.utc)
    closing=snapshot.get('mode')=='CLOSING'
    if not snapshot.get('usable'):return None
    if not closing:
        checked=quote_timestamp(snapshot.get('checked_at'))
        if not snapshot.get('is_market_open') or not checked or not 0<=(now-checked).total_seconds()<=45:return None
        if snapshot.get('session_date')!=now.astimezone(INDIA_TIME).date().isoformat():return None
    cards=[]
    sectors=snapshot.get('sectors') or {}
    def sector_names(kind):
        rows=[]
        for row in sectors.get(kind,[]):
            stamp=quote_timestamp(row.get('as_of'))
            if not closing and (not stamp or not 0<=(now-stamp).total_seconds()<=300):continue
            if closing and str(row.get('as_of',''))[:10]!=snapshot.get('session_date'):continue
            rows.append(row['index_name'])
        return ', '.join(rows[:2])
    leaders,laggards=sector_names('leaders'),sector_names('laggards')
    cards.append({'key':'sectors','title':'Sector focus','lines':[
        f'Leading Nifty: {leaders}.' if leaders else 'Relative leadership is not verified.',
        f'Trailing Nifty: {laggards}.' if laggards else 'Relative weakness is not verified.'],
        'href':'/indices','scope':'Relative strength within the covered, aligned indices.'})
    intel=snapshot.get('intelligence') or {}
    intel_stamp=quote_timestamp(intel.get('as_of'))
    valid_intel=bool((intel.get('coverage') or {}).get('stocks',0)>0 and (closing and intel.get('mode')=='CLOSING' and str(intel.get('as_of',''))[:10]==snapshot.get('session_date') or not closing and intel.get('mode')=='CURRENT'
        and intel_stamp and 0<=(now-intel_stamp).total_seconds()<=300))
    if valid_intel:
        lanes=intel.get('lanes',{})
        buy=sum(lanes.get(k,{}).get('count',0) for k in ('BUYING_PRESSURE','ACCUMULATION_WATCH'))
        sell=sum(lanes.get(k,{}).get('count',0) for k in ('SELLING_PRESSURE','DISTRIBUTION_WATCH'))
        conflicts=lanes.get('CONFLICT',{}).get('count',0)
        lines=[f'{buy} buying-side / {sell} selling-side matches in covered liquid instruments.',f'{conflicts} conflicting participation reads.']
        coverage=intel.get('coverage') or {}
        if not closing and 'volume' in coverage and 'liquid' in coverage:
            lines.append(f'Same-time volume baseline: {coverage["volume"]}/{coverage["liquid"]} liquid instruments.')
        if closing:lines=[f'{buy} accumulation-watch / {sell} distribution-watch matches in dated completed evidence.',f'{conflicts} conflicting reads.']
    else:lines=['Participation checks are incomplete. Missing evidence does not pass confirmation.']
    cards.append({'key':'participation','title':'Participation','lines':lines,'href':'/heatmaps',
        'scope':'Observed price/volume pressure; separately dated Delivery/OBV. Institutional owners are not identified.'})
    events=[]
    if valid_intel and not closing:
        for r in intel.get('watchlist_changes',[]):
            stamp=quote_timestamp(r.get('as_of'))
            if stamp and 0<=(now-stamp).total_seconds()<=600:events.append(r)
    symbols=list(dict.fromkeys(r['symbol'] for r in reversed(events)))
    cards.append({'key':'watchlist','title':'Watchlist attention','lines':[
        'Live change monitoring resumes next session.' if closing else
        f'Confirmed recent changes: {", ".join(symbols[:3])}.' if symbols else
        'No confirmed recent changes in the observed watchlist.' if valid_intel else 'Watchlist evidence is not ready.'],
        'href':'/watchlist','scope':'Two distinct provider observations; gaps reset confirmation. No transition is inferred from a missing feed.'})
    return {'as_of':snapshot.get('as_of'),'mode':'CLOSING' if closing else 'CURRENT','cards':cards,
        'scope':'A research checklist from the displayed evidence. Historical cycle/seasonal context is reviewed separately; no automatic entry, exit or price target.'}
