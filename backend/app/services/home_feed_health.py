"""Display freshness, not market direction or an exchange-live entitlement.

No unknown international holiday is treated as an outage. External weekend
recognition is deliberately narrow; everything else remains review/delayed.
"""
from datetime import date, datetime, time, timedelta, timezone
from math import isfinite
from zoneinfo import ZoneInfo

from app.engines.data.upstox.quotes import quote_timestamp
from app.services.market_data_freshness import INDIA_TIME, latest_completed_market_date
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar


def health(colour, label, code, detail):
    return {'colour':colour,'label':label,'code':code,'detail':detail}


def quote_health(row, now, *, family='external', cache_status='READY'):
    state = row.get('status','')
    if state == 'PENDING':
        return health('YELLOW','Updating','PENDING','Initial acquisition is still running')
    price = row.get('price')
    observation = row.get('as_of')
    # Official EOD dates are session labels, not provider tick timestamps.
    if family == 'india' and (type(observation) is date or isinstance(observation,str) and len(observation)==10):
        try:
            session_day = date.fromisoformat(str(observation))
            stamp = datetime.combine(session_day,time(0),INDIA_TIME)
        except ValueError:
            stamp = None
    else:
        stamp = quote_timestamp(observation)
    try:
        valid_price = price is not None and isfinite(float(price)) and float(price)>0
    except (ValueError,TypeError):
        valid_price = False
    if state == 'UNAVAILABLE' or not valid_price or not stamp or stamp > now:
        return health('RED','Missing','MISSING',row.get('reason') or 'Expected price/time not available')
    if cache_status != 'READY' or state == 'STALE':
        return health('YELLOW','Review','STALE','Last saved observation retained; refresh/freshness needs review')
    reference = row.get('reference_check') or {}
    if str(reference.get('status','')).startswith('REVIEW_'):
        return health('YELLOW','Review','REVIEW','Independent daily-reference difference needs review')
    age = (now-stamp).total_seconds()
    if family == 'india':
        local = now.astimezone(INDIA_TIME)
        expected,note = latest_completed_market_date(now)
        try:
            session = build_nse_capital_market_calendar(local.year).session_for(local.date())
            market_open = bool(session and session.opens_at <= local <= session.closes_at)
        except ValueError:
            return health('YELLOW','Review','REVIEW','Verified NSE calendar not available')
        if not note and market_open and state == 'SNAPSHOT' and age <= 300:
            return health('GREEN','Updated','UPDATED','Recent provider observation; not a guarantee of exchange-live entitlement')
        if not note and not market_open and stamp.astimezone(INDIA_TIME).date() == expected:
            return health('GREEN','Updated','UPDATED','Latest expected completed NSE session available; not a live quote')
        return health('YELLOW','Review','STALE','Quote/completed-session reference is behind the expected NSE observation')
    if state == 'SNAPSHOT' and age <= 300:
        return health('GREEN','Updated','UPDATED','Recent provider observation; not a guarantee of exchange-live entitlement')
    # A valid recent Friday observation on a regular weekend is not an error.
    # Do not guess weekday holiday calendars or extended-weekend final closes.
    zone = INDIA_TIME if family == 'mcx' else ZoneInfo('America/New_York')
    local, observed = now.astimezone(zone), stamp.astimezone(zone)
    if local.weekday() >= 5:
        friday = local.date()-timedelta(days=local.weekday()-4)
        latest_weekend_record = observed.date() == friday and observed.hour >= (23 if family == 'mcx' else 16)
        if latest_weekend_record:
            return health('GREEN','Updated','UPDATED','Latest recorded Friday session available on weekend; not live or a verified holiday-calendar claim')
    return health('YELLOW','Delayed / review','DELAYED','Observation is delayed or the exchange session cannot be verified as current')


def annotate_snapshot(snapshot, now=None):
    now = now or datetime.now(timezone.utc)
    cache = snapshot.get('cache_status','READY')
    for key in ('india','global','commodities','futures','volatility'):
        for row in snapshot.get(key,[]):
            family = 'india' if key=='india' else 'mcx' if row.get('name','').startswith('MCX ') else 'external'
            row['health'] = quote_health(row,now,family=family,cache_status=cache)
    snapshot['health_checked_at'] = now.isoformat()
    return snapshot
