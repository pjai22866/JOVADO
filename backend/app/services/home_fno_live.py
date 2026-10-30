"""Independent, bounded current-session futures snapshots for Home.

The global feed cache has a slower collection cycle and is deliberately not a
fallback here. Retained old prices must not look like current positioning.
"""
from copy import deepcopy
from datetime import date, datetime, timezone
from threading import Lock, Thread
from time import monotonic

from sqlalchemy import func, select

from app.db.base import SessionLocal
from app.db.models.fo import FoOi
from app.engines.data.jobs.refresh_nse_fno_reference import refresh_nse_fno_reference
from app.engines.data.upstox.auth import get_active_token
from app.engines.data.upstox.quotes import quote_timestamp
from app.services.home_breadth import session_state
from app.services.home_fno_priority import enrich_fno_priorities
from app.services.home_market_sources import _collect_stock_futures, number
from app.services.market_data_freshness import INDIA_TIME, latest_completed_market_date

ACQUISITION_SECONDS = 15
CACHE_MAX_AGE_SECONDS = 45
MAX_QUOTE_AGE_SECONDS = 300
REFERENCE_RETRY_SECONDS = 15 * 60
MINIMUM_REFERENCE_SYMBOLS = 100
SCOPE = ('Current-session Upstox REST snapshots of stored stock-futures contracts; '
         'not a synchronised exchange tick feed. Price/OI classification needs the '
         'same contract and prior completed session. OI has no independent tick timestamp.')
_lock = Lock()
_value = None
_updated = 0.0
_attempted = 0.0
_busy = False
_failure = None
_reference_attempts = {}
_reference_completed_session = None
_reference_last_result = {}


def _reference_coverage(expected):
    """Small date-indexed aggregate, never a scan of historical option rows."""
    futures = FoOi.instrument.in_(("STF", "FUTSTK"))
    with SessionLocal() as db:
        current = db.scalar(select(func.count(func.distinct(FoOi.symbol))).where(
            futures, FoOi.date == expected, FoOi.close > 0, FoOi.oi >= 0)) or 0
        previous = db.scalar(select(func.max(FoOi.date)).where(futures, FoOi.date < expected))
        prior_count = db.scalar(select(func.count(func.distinct(FoOi.symbol))).where(
            futures, FoOi.date == previous)) if previous else 0
    return current, prior_count or 0


def _recover_reference(now):
    """Bounded catch-up inside the existing background quote acquisition.

    An after-market download failure must not leave tomorrow's live groups
    permanently empty merely because the separate cash refresh succeeded.
    Failure retains unverified quotes; no scan or alert is started.
    """
    global _reference_completed_session, _reference_last_result
    expected, calendar_note = latest_completed_market_date(now)
    if not expected or calendar_note:
        return {"status": "UNAVAILABLE", "reason": "A verified completed NSE session is required for reference recovery."}
    session = expected.isoformat()
    with _lock:
        if _reference_completed_session == session:
            return deepcopy(_reference_last_result)
    try:
        current, prior = _reference_coverage(expected)
    except Exception:
        return {"status": "UNAVAILABLE", "expected_previous_session": session,
                "reason": "Stored F&O reference coverage could not be verified."}
    minimum = max(MINIMUM_REFERENCE_SYMBOLS, (prior * 80 + 99) // 100)
    coverage = {"expected_previous_session": session, "reference_symbols": current,
                "minimum_reference_symbols": minimum}
    if current >= minimum:
        return {"status": "CURRENT", **coverage}
    tick = monotonic()
    with _lock:
        attempted = _reference_attempts.get(session)
        if attempted is not None and tick - attempted < REFERENCE_RETRY_SECONDS:
            return {"status": "BACKOFF", **coverage,
                    "retry_after_seconds": max(1, int(REFERENCE_RETRY_SECONDS - (tick-attempted))),
                    "reason": "Official F&O reference catch-up is pending; retries are limited to once per 15 minutes."}
        _reference_attempts.clear()
        _reference_attempts[session] = tick
    try:
        result = refresh_nse_fno_reference(expected)
        completed = result.get("status") in ("COMPLETED", "ALREADY_CURRENT")
    except Exception:
        # Provider/DB exception text may contain sensitive context. Never
        # include it in a public Home response or stop current quote reads.
        result, completed = {}, False
    outcome = {"status": "COMPLETED" if completed else "UNAVAILABLE", **coverage,
               "accepted_rows": result.get("accepted_rows") if completed else None,
               "reason": None if completed else "Official F&O reference catch-up could not complete; current quotes remain unverified until recovery."}
    if completed and isinstance(result.get("stock_futures_symbols"), int):
        outcome["reference_symbols"] = result["stock_futures_symbols"]
    with _lock:
        _reference_last_result = outcome
        if completed:
            _reference_completed_session = session
    return deepcopy(outcome)


def _collect():
    with SessionLocal() as db:
        token = get_active_token(db)
        if not token:
            raise ValueError('Upstox connection unavailable')
        headers = {'Authorization': f'Bearer {token.access_token}'}
    recovery = _recover_reference(datetime.now(timezone.utc))
    rows = _collect_stock_futures(headers, datetime.now(timezone.utc))
    observed = datetime.now(timezone.utc)
    return {'rows': rows, 'checked_at': observed.isoformat(),
            'session_date': observed.astimezone(INDIA_TIME).date().isoformat(),
            'reference_recovery': recovery}


def _refresh():
    global _value, _updated, _busy, _failure
    try:
        value = _collect()
        with _lock:
            _value, _updated, _failure = value, monotonic(), None
    except Exception:
        # Credentials can appear in provider exception strings. Never expose
        # them or silently retain a prior success as a fresh observation.
        with _lock:
            _updated = 0.0
            _failure = 'Futures quote acquisition failed; check the Upstox connection in Data Health.'
    finally:
        with _lock:
            _busy = False


def _current_row(row, now, session_date):
    stamp = quote_timestamp(row.get('quote_as_of') or row.get('as_of'))
    price = number(row.get('price'))
    return bool(row.get('status') == 'SNAPSHOT' and price is not None and price > 0
        and stamp and stamp <= now and (now-stamp).total_seconds() <= MAX_QUOTE_AGE_SECONDS
        and stamp.astimezone(INDIA_TIME).date().isoformat() == session_date)


def _reference_date(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def _gate_daily_classification(rows, now):
    """A recent trade cannot turn an older reference window into today's group."""
    expected, calendar_note = latest_completed_market_date(now)
    today = now.astimezone(INDIA_TIME).date()
    for row in rows:
        baseline = row.get('baseline_contract') or {}
        expiry = _reference_date(row.get('expiry'))
        baseline_close, baseline_oi = number(baseline.get('close')), number(baseline.get('oi'))
        verified = bool(expected and not calendar_note and expiry and expiry >= today
            and row.get('same_contract_baseline') is True
            and _reference_date(row.get('previous_session')) == expected
            and _reference_date(baseline.get('date')) == expected
            and _reference_date(baseline.get('expiry')) == expiry
            and row.get('instrument_key') and baseline.get('instrument_key') == row.get('instrument_key')
            and baseline_close is not None and baseline_close > 0
            and baseline_oi is not None and baseline_oi > 0)
        row['classification_verified'] = verified
        row['expected_previous_session'] = expected.isoformat() if expected else None
        if verified:
            continue
        row['observed_group'] = row.get('group')
        row['observed_reason'] = row.get('reason')
        row['group'] = 'UNAVAILABLE'
        reference = expected.isoformat() if expected and not calendar_note else 'a verified NSE calendar date'
        reason = ('Daily price/OI classification withheld: an exact prior completed NSE session reference '
                  f'({reference}) for the same active instrument and expiry is required. '
                  'Retained changes describe their stored reference window, not a verified one-session move.')
        row['classification_reason'] = row['reason'] = reason
    return rows


def fno_live_snapshot(now=None):
    """Return fresh rows only; UI polling cannot renew provider timestamps."""
    global _busy, _attempted
    now = now or datetime.now(timezone.utc)
    day, opened, note = session_state(now)
    with _lock:
        if opened and not _busy and monotonic()-_attempted > ACQUISITION_SECONDS:
            _busy = True
            _attempted = monotonic()
            Thread(target=_refresh, daemon=True, name='home-fno-live').start()
        retained = deepcopy(_value) if _value else None
        current = bool(retained and _updated and monotonic()-_updated <= CACHE_MAX_AGE_SECONDS
            and retained.get('session_date') == day)
        refreshing, failure = _busy, _failure

    rows = [r for r in (retained or {}).get('rows', []) if _current_row(r, now, day)] if current and opened else []
    contexts = {}
    if rows:
        rows = _gate_daily_classification(rows, now)
        # Same current cash snapshots used by Home sectors. A missing mapped
        # sector stays unknown; no stored research read is substituted.
        from app.services.home_breadth import breadth_snapshot
        cash = breadth_snapshot()
        if cash.get('usable') and cash.get('session_date') == day:
            contexts = {symbol: {**row, 'session_date': day}
                        for symbol, row in cash.get('stock_map', {}).items()}
        rows = enrich_fno_priorities(rows, now, contexts)
        from app.services.fno_restrictions import restrictions_snapshot, symbol_restriction
        restrictions = restrictions_snapshot(now)
        for row in rows:
            if not row['classification_verified']:
                # The generic no-direction check precedes reference checks in
                # priority evaluation; retain this more useful factual reason.
                row['priority']['reasons'] = [row['classification_reason']]
            row['restriction'] = symbol_restriction(restrictions, row['symbol'])
            if row['restriction']['ban_status'] == 'IN_BAN':
                row['priority'] = {**row['priority'], 'level': 'CAUTION', 'label': 'In ban · caution', 'sort_order': 2,
                                   'reasons': ['Official F&O ban: no fresh positions. Dated restriction is separate from positioning.', *row['priority']['reasons']]}
        rows.sort(key=lambda r: (r['priority']['sort_order'], r.get('symbol', '')))
    universe = len((retained or {}).get('rows', []))
    status = ('CLOSED' if not opened else 'READY' if rows and len(rows) == universe
              else 'PARTIAL' if rows else 'UNAVAILABLE' if failure or current else 'WARMING' if not retained else 'STALE')
    reason = (note or 'NSE session is closed; current positioning is unavailable.' if not opened
              else failure or (None if rows else 'No valid current-session futures quotes available.' if current
                               else 'Current futures snapshots are updating.' if refreshing else 'Current futures snapshot unavailable.'))
    stamps = [quote_timestamp(r.get('quote_as_of') or r.get('as_of')) for r in rows]
    return {'rows': rows, 'usable': bool(rows and opened and current), 'status': status,
            'cache_status': 'CLOSED' if not opened else 'READY' if current else 'STALE' if retained else 'WARMING',
            'session_date': day, 'is_market_open': opened, 'as_of': max(stamps).isoformat() if stamps else None,
            'checked_at': (retained or {}).get('checked_at'), 'refreshing': refreshing,
            'acquisition_seconds': ACQUISITION_SECONDS, 'poll_seconds': 5,
            'covered': len(rows), 'universe': universe, 'excluded': universe-len(rows),
            'classification_covered': sum(r['classification_verified'] for r in rows),
            'classification_unverified': sum(not r['classification_verified'] for r in rows),
            'reference_recovery': (retained or {}).get('reference_recovery'),
            'scope': SCOPE, 'reason': reason}
