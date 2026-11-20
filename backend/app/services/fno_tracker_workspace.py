"""Bounded read-only web projection of the completed-session F&O tracker."""
from threading import Lock
from time import monotonic
from sqlalchemy import text
from app.services.market_data_freshness import latest_completed_market_date
from app.services.fno_tracker_context import load_context, load_option_activity
from app.services.fno_tracker_preview_image import current_cycles

_lock=Lock()
_cache={}


def common_session(db):
    expected,note=latest_completed_market_date()
    if expected is None:return None,expected,note
    day=db.execute(text("SELECT LEAST((SELECT max(date) FROM india.fo_oi WHERE instrument IN ('STF','FUTSTK') AND date<=:day),(SELECT max(date) FROM india.prices WHERE date<=:day),(SELECT max(date) FROM india.index_value_history WHERE source='NIFTY_INDICES_OFFICIAL' AND date<=:day))"),{'day':expected}).scalar()
    return day,expected,note


def workspace(db):
    day,expected,note=common_session(db)
    if day is None:return {'status':'PENDING','rows':[],'reason':'Completed futures, cash and index reference required.'}
    with _lock:
        cached=_cache.get(day)
        if cached and monotonic()-cached[0]<300:return cached[1]
        data=load_context(db,day)
        rows=[]
        for r in data['rows']:
            strength=r['strength'] or {};d=r['delivery'];g=r['gcd']
            cycles=current_cycles((g.get('payload') or {}).get('candidates',[]),day)
            rows.append({'symbol':r['symbol'],'contracts':r['contracts'],
                'rs':strength.get('windows',{}),'sector_rs':strength.get('sector_windows',{}),
                'rank_change':strength.get('rank_change'),
                'delivery':{'as_of':d.get('data_as_of'),'status':d.get('status'),'trend':d.get('short_trend'),'baseline_trend':d.get('baseline_trend'),'five_vs_prior_15d':d.get('five_vs_prior_15d'),'obv':d.get('obv',{}).get('trend')},
                'seasonality':r['seasonality'],
                'gcd':{'as_of':g.get('as_of'),'status':g['status'],'stored_count':len((g.get('payload') or {}).get('candidates',[])),
                    'cycles':[{'direction':c['cycle'].get('direction'),'state':c['cycle'].get('state'),'anchor_date':c['cycle'].get('anchor_date'),'validation':c['cycle'].get('validation',{}).get('status')} for c in cycles]}})
        value={'status':'READY' if day==expected else 'DATED_REFERENCE','as_of':day,'expected_session':expected,'calendar_note':note,'rows':rows,
            'scope':'Completed sessions; each futures expiry independent. Sign-based buildup, no materiality/liquidity gates. Rollover can dominate OI changes.',
            'options_scope':'Completed option archives; live stock option chains and intraday snapshot comparison pending.'}
        _cache.clear();_cache[day]=(monotonic(),value)
        return value


def stock_options(db,symbol,day):
    exists=db.execute(text("SELECT 1 FROM india.fo_oi WHERE date=:day AND symbol=:symbol AND instrument IN ('STF','FUTSTK') LIMIT 1"),{'day':day,'symbol':symbol}).scalar()
    if not exists:return None
    return load_option_activity(db,symbol,day)
