"""Read-only contract-preserving futures activity evidence; no alert side effects."""
from math import isfinite
from sqlalchemy import text


def positive(value, *, zero=False):
    try:
        value = float(value)
        return value if isfinite(value) and (value >= 0 if zero else value > 0) else None
    except (ValueError, TypeError, OverflowError):
        return None


def classify(price_change, oi_change):
    if price_change is None or oi_change is None:
        return 'PENDING'
    if price_change == 0 or oi_change == 0:
        return 'MIXED'
    if price_change > 0:
        return 'LONG_BUILDUP' if oi_change > 0 else 'SHORT_COVERING'
    return 'SHORT_BUILDUP' if oi_change > 0 else 'LONG_UNWINDING'


def contract_window(rows, dates):
    """Require every reference session and exactly one contract identity."""
    identities = {(r['symbol'], r['expiry']) for r in rows}
    if len(identities) != 1:
        return {'status': 'PENDING', 'reason': 'Missing or mixed contract identity'}
    by_date = {r['date']: r for r in rows}
    if len(by_date) != len(rows):
        return {'status': 'PENDING', 'reason': 'Duplicate contract session'}
    selected = [by_date.get(d) for d in dates]
    if len(dates) < 2 or any(r is None or positive(r['close']) is None or positive(r['oi'], zero=True) is None for r in selected):
        return {'status': 'PENDING', 'reason': 'Incomplete valid same-contract history'}
    if positive(selected[0]['oi']) is None:
        return {'status': 'PENDING', 'reason': 'Zero baseline OI; percentage undefined'}
    price = (float(selected[-1]['close']) / float(selected[0]['close']) - 1) * 100
    oi = (float(selected[-1]['oi']) / float(selected[0]['oi']) - 1) * 100
    sessions = []
    for before, after in zip(selected, selected[1:]):
        # A zero prior OI has no valid percentage baseline.
        dp = float(after['close']) - float(before['close'])
        do = float(after['oi']) - float(before['oi']) if positive(before['oi']) is not None else None
        sessions.append(classify(dp, do))
    return {'status': 'READY', 'price_change_pct': price, 'oi_change_pct': oi,
            'group': classify(price, oi), 'session_groups': sessions,
            'counts': {g: sessions.count(g) for g in sorted(set(sessions))},
            'last_three': sessions[-3:], 'start': dates[0], 'end': dates[-1],
            'scope': 'Sign-based description, no materiality threshold or trade signal'}


def load_activity(db, as_of):
    from app.domains.technical_screener.ohlc import reference_dates
    try:
        dates = [*reference_dates(as_of, 20), as_of]
    except ValueError:
        return {'status': 'PENDING', 'as_of': as_of, 'reason': 'Verified NSE calendar required', 'rows': []}
    records = db.execute(text("SELECT date,symbol,expiry,close,oi,volume FROM india.fo_oi WHERE date=ANY(:dates) AND instrument IN ('STF','FUTSTK') ORDER BY symbol,expiry,date"), {'dates': dates}).mappings().all()
    grouped = {}
    for r in records:
        if r['expiry'] >= as_of:
            grouped.setdefault((r['symbol'], r['expiry']), []).append(dict(r))
    result = []
    for (symbol, expiry), history in sorted(grouped.items()):
        if not any(r['date'] == as_of for r in history):
            continue
        result.append({'symbol': symbol, 'expiry': expiry,
                       'rollover_watch': (expiry-as_of).days <= 7,
                       'windows': {str(n): contract_window(history, dates[-n-1:]) for n in (5,10,20)}})
    return {'status': 'READY', 'as_of': as_of, 'dates': dates, 'rows': result,
            'scope': 'Each expiry independent; no stitched futures returns. Raw OI units retained; no cross-contract size ranking.'}
