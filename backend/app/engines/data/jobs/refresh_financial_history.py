"""Single-worker, resumable financial history collection (no paid source)."""
import argparse
import json
import time
from sqlalchemy import text
from app.db.base import engine
from app.engines.research.financial_history import coverage, history_status, safe_symbol, save_capture

LOCK = 168732091


def enqueue(symbols):
    with engine.begin() as conn:
        for symbol in symbols:
            conn.execute(text('INSERT INTO india.financial_download_queue (symbol) VALUES (:s) ON CONFLICT DO NOTHING'), {'s': safe_symbol(symbol)})


def collection_result(payload, saved):
    """No-data is a symbol result, not evidence of a provider outage."""
    report = saved['history_coverage'] if saved else coverage({})
    if saved:
        from app.engines.research.financial_requirements import download_requirements
        report = {**report, 'research_readiness': download_requirements(saved)}
    outcome = payload.get('source_outcome', 'TEMPORARY_ERROR')
    if outcome == 'NO_STATEMENTS':
        return 'UNAVAILABLE', report, False, False, 720
    if outcome == 'IDENTITY_MISMATCH':
        return 'IDENTITY_REVIEW', report, False, False, 168
    if saved is not None and payload['status'] != 'UNAVAILABLE':
        return report['status'], report, True, False, 24 if outcome == 'PARTIAL_ERROR' else 168
    return 'RETRY', report, False, True, None


def collect(limit=20, delay=15, max_seconds=900):
    from app.engines.research.company_financials import _cached_financials
    start = time.monotonic()
    completed = 0
    failures = 0
    with engine.connect() as lock_conn:
        if not lock_conn.execute(text('SELECT pg_try_advisory_lock(:key)'), {'key': LOCK}).scalar():
            return {'processed': 0, 'reason': 'Another financial worker is active.'}
        try:
            # Only the holder of the global lock may recover interrupted claims.
            with engine.begin() as conn:
                conn.execute(text("UPDATE india.financial_download_queue SET state='QUEUED' WHERE state='RUNNING'"))
            while completed < limit and time.monotonic() - start < max_seconds:
                with engine.begin() as conn:
                    symbol = conn.execute(text("SELECT symbol FROM india.financial_download_queue WHERE state <> 'RUNNING' AND next_attempt <= now() ORDER BY next_attempt,symbol LIMIT 1 FOR UPDATE SKIP LOCKED")).scalar()
                    if not symbol:
                        break
                    conn.execute(text("UPDATE india.financial_download_queue SET state='RUNNING',last_attempt=now(),attempts=attempts+1 WHERE symbol=:s"), {'s': symbol})
                try:
                    payload = _cached_financials(symbol, time.time_ns())
                    saved = save_capture(payload)
                    state, report, healthy, transient_error, retry_hours = collection_result(payload, saved)
                    reason = payload.get('reason')
                except Exception as exc:
                    # No credentials, URLs or response bodies are written to logs.
                    healthy, state, report, reason = False, 'RETRY', coverage({}), f'Financial collection failed ({type(exc).__name__}).'
                    transient_error, retry_hours = True, None
                with engine.begin() as conn:
                    conn.execute(text("""UPDATE india.financial_download_queue SET state=:state,coverage=CAST(:coverage AS jsonb),reason=:reason,
                        last_success=CASE WHEN :healthy THEN now() ELSE last_success END,
                        next_attempt=now() + interval '1 hour' * COALESCE(:retry_hours,6 * LEAST(attempts,8)) WHERE symbol=:s"""), {'s': symbol, 'state': state, 'coverage': json.dumps(report), 'reason': reason, 'healthy': healthy, 'retry_hours': retry_hours})
                completed += 1
                failures = failures + 1 if transient_error else 0
                print(json.dumps({'symbol': symbol, 'state': state, 'coverage': report['status']}), flush=True)
                if failures >= 3:
                    break
                if completed < limit and time.monotonic() - start + delay < max_seconds:
                    time.sleep(delay)
        finally:
            lock_conn.execute(text('SELECT pg_advisory_unlock(:key)'), {'key': LOCK})
    return {'processed': completed, 'stopped_after_consecutive_failures': failures >= 3}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--symbols', default='')
    parser.add_argument('--enqueue-all', action='store_true')
    parser.add_argument('--status', action='store_true')
    parser.add_argument('--limit', type=int, default=20)
    parser.add_argument('--delay-seconds', type=float, default=15)
    parser.add_argument('--max-seconds', type=int, default=900)
    args = parser.parse_args()
    if args.symbols:
        enqueue([s.strip() for s in args.symbols.split(',') if s.strip()])
    if args.enqueue_all:
        with engine.connect() as conn:
            symbols = conn.execute(text("SELECT symbol FROM india.nse_symbols WHERE series='EQ' ORDER BY symbol")).scalars().all()
        enqueue(symbols)
    if not args.status:
        if args.limit < 1 or args.delay_seconds < 0 or args.max_seconds < 1:
            parser.error('Limits must be positive and delay cannot be negative.')
        print(json.dumps(collect(args.limit, args.delay_seconds, args.max_seconds)))
    print(json.dumps(history_status(), default=str))


if __name__ == '__main__':
    main()
