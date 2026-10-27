"""Transparent current-session F&O *review order*, not a trade or probability.

Price/OI classification is supplied by the same-contract quote adapter. This
module never promotes a large OI change alone. Missing data stays unknown and
old completed-session data cannot become an intraday confirmation.
"""
from copy import deepcopy
from datetime import date, datetime, timezone
from math import isfinite

from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.engines.data.upstox.quotes import quote_timestamp
from app.services.market_data_freshness import INDIA_TIME, latest_completed_market_date

GROUP_DIRECTION = {
    'LONG_BUILDUP': (1, 1), 'SHORT_COVERING': (1, -1),
    'SHORT_BUILDUP': (-1, 1), 'LONG_UNWINDING': (-1, -1),
}
DEFAULT_MIN_TURNOVER_INR = 10_000_000  # Published current-session review gate: ₹1 crore.
MAX_QUOTE_AGE_SECONDS = 300
MAX_CONTEXT_ALIGNMENT_SECONDS = 120


def _number(value):
    try:
        number = float(value)
        return number if isfinite(number) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def review_priority(row, now=None, context=None, *, min_turnover_inr=DEFAULT_MIN_TURNOVER_INR):
    """Return reason-labelled eligibility and checks for one named contract.

    Optional context must be current cash relative returns from the same
    session: {session_date, as_of, vs_nifty_pp, vs_sector_pp}. Neither a missing
    sector nor an older scan-hub context is treated as supporting evidence.
    """
    now = now or datetime.now(timezone.utc)
    checks = []
    thresholds = {
        'max_quote_age_seconds': MAX_QUOTE_AGE_SECONDS,
        'max_relative_context_alignment_seconds': MAX_CONTEXT_ALIGNMENT_SECONDS,
        'min_current_session_turnover_proxy_inr': min_turnover_inr,
        'rollover_caution_calendar_days': 7,
        'relative_comparison': 'Current-session cash return minus Nifty / mapped sector return; zero is neutral',
    }
    scope = ('Research review order only; not a win probability, buy/sell instruction or guarantee. '
             'Turnover is futures last price × provider volume, not exact traded value. '
             'Price/OI use the same named contract; OI has no independent tick timestamp.')

    def result(level, reasons):
        labels = {'REVIEW_FIRST':'Review first', 'WATCH':'Watch', 'CAUTION':'Caution', 'UNAVAILABLE':'Unverified'}
        return {'level':level, 'label':labels[level], 'sort_order':{'REVIEW_FIRST':0,'WATCH':1,'CAUTION':2,'UNAVAILABLE':3}[level],
                'reasons':reasons, 'checks':checks, 'thresholds':thresholds, 'scope':scope,
                'as_of':row.get('quote_as_of'), 'context_as_of':(context or {}).get('as_of')}

    def check(name, state, detail, **extra):
        checks.append({'name':name, 'state':state, 'detail':detail, **extra})

    if now.tzinfo is None:
        return result('UNAVAILABLE',['Evaluation time has no verified timezone'])
    local = now.astimezone(INDIA_TIME)
    try:
        session = build_nse_capital_market_calendar(local.year).session_for(local.date())
    except ValueError:
        return result('UNAVAILABLE',['Verified NSE session calendar unavailable'])
    if not session or not session.opens_at <= local <= session.closes_at:
        return result('UNAVAILABLE',['NSE cash session is closed; no current-session review priority'])
    direction = GROUP_DIRECTION.get(row.get('group'))
    if not direction:
        return result('UNAVAILABLE',['No material directional price/OI group to prioritise'])
    stamp = quote_timestamp(row.get('quote_as_of'))
    if (row.get('status') != 'SNAPSHOT' or not stamp or stamp>now
        or (now-stamp).total_seconds()>MAX_QUOTE_AGE_SECONDS
        or stamp.astimezone(INDIA_TIME).date()!=local.date()):
        check('Fresh contract quote','UNKNOWN','A matching current-session quote within five minutes is required')
        return result('UNAVAILABLE',['Quote is old, missing, future-dated or not a current-session snapshot'])
    check('Fresh contract quote','SUPPORTING','Current-session provider last trade within five minutes')
    expiry = _day(row.get('expiry'))
    expected_previous, calendar_note = latest_completed_market_date(now)
    identity = row.get('baseline_contract') or {}
    if (not expiry or expiry<local.date() or not row.get('same_contract_baseline')
        or calendar_note or _day(row.get('previous_session'))!=expected_previous
        or _day(identity.get('expiry'))!=expiry or _day(identity.get('date'))!=expected_previous
        or not row.get('instrument_key') or identity.get('instrument_key')!=row.get('instrument_key')):
        check('Same-contract reference','UNKNOWN','Active expiry and exact prior completed NSE session reference are required')
        return result('UNAVAILABLE',['Expired contract, mismatched contract or missing exact prior-session baseline'])
    price, oi = _number(row.get('price')), _number(row.get('oi'))
    price_change, oi_change = _number(row.get('price_change_pct')), _number(row.get('oi_change_pct'))
    if (price is None or price<=0 or oi is None or oi<0 or price_change is None or oi_change is None
        or direction[0]*price_change<=0 or direction[1]*oi_change<=0):
        check('Same-contract reference','UNKNOWN','Valid price/OI and direction-consistent changes are required')
        return result('UNAVAILABLE',['Invalid price/OI or inconsistent positioning group'])
    check('Same-contract reference','SUPPORTING',f'Same expiry {expiry}; reference {expected_previous}')
    if row.get('rollover_window') or (expiry-local.date()).days<=7:
        check('Expiry / rollover','CAUTION','Near-expiry OI movement can include rollover; no priority promotion')
        return result('CAUTION',['Expiry / rollover review required before comparing OI changes'])
    check('Expiry / rollover','SUPPORTING','Outside the seven-calendar-day rollover caution window')
    if oi == 0:
        return result('CAUTION',['No positive current open interest; do not promote a closed-out contract'])

    volume, turnover, vwap = _number(row.get('futures_volume')), _number(row.get('turnover_proxy_inr')), _number(row.get('average_price'))
    # Recompute rather than trust a derived value from another observation.
    expected_turnover = _number(price*volume) if volume is not None and volume>0 else None
    if (expected_turnover is None or turnover is None or turnover<=0
        or abs(turnover-expected_turnover)>max(.01,expected_turnover*1e-6)):
        check('Current-session liquidity','UNKNOWN','Positive current futures volume and its matching turnover proxy are required')
    elif turnover < min_turnover_inr:
        check('Current-session liquidity','CAUTION','Current-session turnover proxy is below the published review gate',value_inr=turnover)
        return result('CAUTION',['Low observed futures liquidity; no priority promotion'])
    else:
        check('Current-session liquidity','SUPPORTING','Current-session turnover proxy meets the published review gate',value_inr=turnover)
    if vwap is None or vwap<=0:
        check('Intraday VWAP alignment','UNKNOWN','Provider average price / intraday VWAP is unavailable')
    else:
        spread=(price/vwap-1)*100
        state='SUPPORTING' if direction[0]*spread>0 else 'NEUTRAL' if spread==0 else 'CONFLICTING'
        check('Intraday VWAP alignment',state,'Above VWAP supports positive-price groups; below VWAP supports negative-price groups',difference_pct=round(spread,3))
    context = context or {}
    context_stamp = quote_timestamp(context.get('as_of'))
    current_context = (context_stamp and context_stamp<=now
        and (now-context_stamp).total_seconds()<=MAX_QUOTE_AGE_SECONDS
        and abs((context_stamp-stamp).total_seconds())<=MAX_CONTEXT_ALIGNMENT_SECONDS
        and context_stamp.astimezone(INDIA_TIME).date()==local.date()
        and _day(context.get('session_date'))==local.date())
    for name,field in (('Relative to Nifty','vs_nifty_pp'),('Relative to mapped sector','vs_sector_pp')):
        value = _number(context.get(field)) if current_context else None
        state='UNKNOWN' if value is None else 'SUPPORTING' if direction[0]*value>0 else 'NEUTRAL' if value==0 else 'CONFLICTING'
        check(name,state,'Current-session cash relative return; historical context is not substituted',difference_pp=value)
    evidence = [c for c in checks if c['name'] in ('Current-session liquidity','Intraday VWAP alignment','Relative to Nifty','Relative to mapped sector')]
    if all(c['state']=='SUPPORTING' for c in evidence):
        return result('REVIEW_FIRST',['Observed liquidity, intraday VWAP and both current relative checks support this group'])
    waiting=[c['name'] for c in evidence if c['state']!='SUPPORTING']
    return result('WATCH',['Further confirmation needed: '+', '.join(waiting)])


def enrich_fno_priorities(rows, now=None, contexts=None, *, min_turnover_inr=DEFAULT_MIN_TURNOVER_INR):
    """Return detached rows; presentation enrichment does not mutate quote cache."""
    now = now or datetime.now(timezone.utc)
    result = deepcopy(rows)
    for row in result:
        row['priority']=review_priority(row,now,(contexts or {}).get(row.get('symbol')),min_turnover_inr=min_turnover_inr)
    return result
