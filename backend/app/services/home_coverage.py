"""Explain exclusions without counting an old/missing quote as unchanged."""
from collections import Counter
from app.engines.data.upstox.quotes import quote_timestamp
from app.services.home_live_projection import number
from app.services.market_data_freshness import INDIA_TIME


def coverage_breakdown(metadata, quotes, now):
    day=now.astimezone(INDIA_TIME).date()
    key_counts=Counter(r.get('upstox_instrument_key') for r in metadata if r.get('upstox_instrument_key'))
    groups={k:[] for k in ('CURRENT','UNMAPPED','AMBIGUOUS_MAPPING','NO_QUOTE','INVALID_QUOTE','UNVERIFIED_TIME','PREVIOUS_SESSION','STALE_TRADE')}
    for row in metadata:
        key=row.get('upstox_instrument_key');raw=quotes.get(key,{})
        stamp=quote_timestamp(raw.get('last_trade_time'))
        price,change=number(raw.get('last_price')),number(raw.get('net_change'))
        if not key:reason='UNMAPPED'
        elif key_counts[key]>1:reason='AMBIGUOUS_MAPPING'
        elif not raw:reason='NO_QUOTE'
        elif price is None or price<=0 or change is None or price-change<=0:reason='INVALID_QUOTE'
        elif not stamp or stamp>now:reason='UNVERIFIED_TIME'
        elif stamp.astimezone(INDIA_TIME).date()!=day:reason='PREVIOUS_SESSION'
        elif (now-stamp).total_seconds()>300:reason='STALE_TRADE'
        else:reason='CURRENT'
        groups[reason].append(row['symbol'])
    return {'universe':len(metadata),'mapped':sum(bool(r.get('upstox_instrument_key')) for r in metadata),
        'groups':{k:{'count':len(v),'examples':v[:8]} for k,v in groups.items()},
        'scope':'Mutually exclusive per-symbol reasons. A stale last trade may mean an inactive instrument or a feed issue; the cause is not inferred. Mapping does not imply liquidity. Same-time volume history is a separate check.'}


def refresh_cash_mapping(now):
    """One daily authoritative master refresh, independent of Telegram usage."""
    from app.services.live_market_history import read_state,write_state
    from app.engines.data.upstox.instruments import map_instrument_keys
    state=read_state('cash-instrument-map');day=now.astimezone(INDIA_TIME).date().isoformat()
    if state.get('day')==day or now.timestamp()-state.get('attempted_at',0)<900:return state
    state['attempted_at']=now.timestamp()
    try:
        result=map_instrument_keys()
        state.update(day=day,status='READY',matched=result['matched'],total=result['total_symbols'],
            unmatched=len(result['unmatched']),unmatched_examples=result['unmatched'][:20])
    except Exception:state['status']='RETRY_PENDING'
    write_state('cash-instrument-map',state)
    return state
