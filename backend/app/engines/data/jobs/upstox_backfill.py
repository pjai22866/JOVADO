"""Resumable historical-candle backfill job (footprint project, phase 2).

Populates india.intraday_candles with real 1-minute and 60-minute OHLCV
candles from Upstox V3, for every symbol that has an
upstox_instrument_key (run app.engines.data.upstox.instruments first).

Chunking respects Upstox's documented per-request range limits (verified
live, not assumed): unit=minutes,interval<=15 -> max ~1 month/request;
unit=hours -> max ~1 quarter/request. This job walks backwards from
to_date to from_date in fixed-size windows comfortably under those caps.

Resumable: india.upstox_backfill_jobs tracks the oldest date already
fetched per (symbol, timeframe). Killing and restarting this job skips
completed chunks instead of re-fetching them. One symbol/timeframe
erroring (e.g. exhausted 429 retries) doesn't abort the rest of the run --
same "log and continue" resilience already used in daily_pipeline.py /
recompute_verdicts.py.

Standalone entrypoint runs the pilot batch only:
    backend/.venv/bin/python -m app.engines.data.jobs.upstox_backfill
Full-universe backfill is the same code with a longer symbol list, run
after the pilot's output has been validated.
"""
from __future__ import annotations

import argparse
import logging
import time
from datetime import date, datetime, timedelta, timezone

import httpx
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import SessionLocal, engine
from app.db.models.intraday_candle import IntradayCandle
from app.domains.market_data.equity_sessions import IST
from app.domains.technical_screener.hourly import HOUR, hourly_windows
from app.domains.technical_screener.sma import valid_close
from app.engines.data.upstox.auth import get_active_token
from app.engines.data.upstox.candles import NotConnectedError, fetch_historical_candles

logger = logging.getLogger(__name__)

# ~10 liquid large-caps for pilot validation before scaling to the full
# Nifty 500 universe (per plan: validate correctness first).
PILOT_SYMBOLS = [
    "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "INFY",
    "LT", "SBIN", "BHARTIARTL", "ITC", "AXISBANK",
]

# (storage timeframe label, Upstox unit, Upstox interval, safe chunk size in days)
TIMEFRAME_SPECS = [
    ("1minute", "minutes", "1", 28),
    ("60minute", "hours", "1", 80),
]

REQUEST_DELAY_SECONDS = 0.3
MAX_RETRIES = 3


def _chunk_windows(from_date: date, to_date: date, chunk_days: int) -> list[tuple[date, date]]:
    """Windows walking backwards from to_date to from_date, newest first."""
    windows = []
    cur_to = to_date
    while cur_to >= from_date:
        cur_from = max(from_date, cur_to - timedelta(days=chunk_days - 1))
        windows.append((cur_from, cur_to))
        cur_to = cur_from - timedelta(days=1)
    return windows


def _get_instrument_keys(symbols: list[str]) -> dict[str, str]:
    with engine.connect() as con:
        rows = con.execute(
            text(
                "SELECT symbol, upstox_instrument_key FROM india.nse_symbols "
                "WHERE symbol = ANY(:symbols) AND upstox_instrument_key IS NOT NULL"
            ),
            {"symbols": symbols},
        ).fetchall()
    return {r[0]: r[1] for r in rows}


def _get_checkpoint(symbol: str, timeframe: str) -> dict | None:
    with engine.connect() as con:
        row = con.execute(
            text(
                "SELECT last_completed_to_date, status FROM india.upstox_backfill_jobs "
                "WHERE symbol = :symbol AND timeframe = :timeframe"
            ),
            {"symbol": symbol, "timeframe": timeframe},
        ).fetchone()
    return {"last_completed_to_date": row[0], "status": row[1]} if row else None


def _upsert_checkpoint(symbol: str, timeframe: str, last_completed_to_date: date | None, status: str, error: str | None = None):
    with engine.begin() as con:
        con.execute(
            text(
                """
                INSERT INTO india.upstox_backfill_jobs (symbol, timeframe, last_completed_to_date, status, error, updated_at)
                VALUES (:symbol, :timeframe, :last_completed_to_date, :status, :error, now())
                ON CONFLICT (symbol, timeframe) DO UPDATE SET
                    last_completed_to_date = EXCLUDED.last_completed_to_date,
                    status = EXCLUDED.status,
                    error = EXCLUDED.error,
                    updated_at = now()
                """
            ),
            {
                "symbol": symbol, "timeframe": timeframe,
                "last_completed_to_date": last_completed_to_date, "status": status, "error": error,
            },
        )


_INSERT_BATCH_SIZE = 500  # keeps bind params (10/row) well under Postgres's 65535 limit --
                          # a single 1-month, 1-minute chunk is ~10.5k rows, so one INSERT per chunk overflows it


def _store_candles(symbol: str, timeframe: str, candles: list[dict]):
    if not candles:
        return
    now = datetime.now(tz=timezone.utc)
    rows = [
        {"symbol": symbol, "timeframe": timeframe, "ts": c["ts"], "open": c["open"], "high": c["high"],
         "low": c["low"], "close": c["close"], "volume": c["volume"], "source": "upstox_v3", "fetched_at": now}
        for c in candles
    ]
    with engine.begin() as con:
        for i in range(0, len(rows), _INSERT_BATCH_SIZE):
            batch = rows[i:i + _INSERT_BATCH_SIZE]
            stmt = pg_insert(IntradayCandle).values(batch)
            stmt = stmt.on_conflict_do_nothing(index_elements=["symbol", "timeframe", "ts"])
            con.execute(stmt)


def _fetch_with_retry(db, instrument_key, unit, interval, chunk_from, chunk_to):
    for attempt in range(MAX_RETRIES):
        try:
            return fetch_historical_candles(db, instrument_key, unit, interval, chunk_from, chunk_to)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429 and attempt < MAX_RETRIES - 1:
                backoff = 2 ** (attempt + 1)
                logger.warning("429 rate limited, backing off %ss (attempt %d/%d)", backoff, attempt + 1, MAX_RETRIES)
                time.sleep(backoff)
                continue
            raise


def run_backfill(symbols: list[str], from_date: date, to_date: date) -> dict:
    db = SessionLocal()
    instrument_keys = _get_instrument_keys(symbols)
    missing = [s for s in symbols if s not in instrument_keys]
    if missing:
        logger.warning("no upstox_instrument_key for: %s (run instruments.map_instrument_keys first)", missing)

    summary = {"symbols_processed": 0, "candles_stored": 0, "errors": []}

    try:
        for symbol in symbols:
            instrument_key = instrument_keys.get(symbol)
            if instrument_key is None:
                continue

            for timeframe, unit, interval, chunk_days in TIMEFRAME_SPECS:
                checkpoint = _get_checkpoint(symbol, timeframe)
                covered_to = checkpoint["last_completed_to_date"] if checkpoint else None
                # "done" only means done for the range that run actually covered -- a
                # prior run with a narrower from_date can leave status='done' while this
                # request's from_date reaches further back, so trust it only when the
                # earlier coverage already extends past what's being asked for now.
                if checkpoint and checkpoint["status"] == "done" and covered_to is not None and covered_to <= from_date:
                    logger.info("%s/%s: already done, skipping", symbol, timeframe)
                    continue

                resume_before = covered_to
                windows = _chunk_windows(from_date, to_date, chunk_days)
                if resume_before:
                    # A window can straddle the checkpoint boundary (e.g. the
                    # whole requested range fits in one chunk) -- clip it to
                    # just the still-missing portion instead of dropping it
                    # outright, or that portion is silently never fetched.
                    remaining = []
                    for w_from, w_to in windows:
                        if w_from >= resume_before:
                            continue  # fully already covered
                        remaining.append((w_from, min(w_to, resume_before - timedelta(days=1))))
                    windows = remaining
                    logger.info("%s/%s: resuming, %d chunks remaining", symbol, timeframe, len(windows))

                try:
                    for chunk_from, chunk_to in windows:
                        candles = _fetch_with_retry(db, instrument_key, unit, interval, chunk_from, chunk_to)
                        _store_candles(symbol, timeframe, candles)
                        summary["candles_stored"] += len(candles)
                        _upsert_checkpoint(symbol, timeframe, chunk_from, "in_progress")
                        time.sleep(REQUEST_DELAY_SECONDS)

                    _upsert_checkpoint(symbol, timeframe, from_date, "done")
                except Exception as exc:
                    logger.error("%s/%s: failed: %s", symbol, timeframe, exc)
                    _upsert_checkpoint(symbol, timeframe, resume_before, "error", str(exc))
                    summary["errors"].append({"symbol": symbol, "timeframe": timeframe, "error": str(exc)})

            summary["symbols_processed"] += 1
    finally:
        db.close()

    logger.info("backfill complete: %s", summary)
    return summary


def backfill_sma_hours(symbols: list[str], *, history_bars: int = 201, request_delay: float = REQUEST_DELAY_SECONDS) -> dict:
    """Fetch only the completed history needed for SMA 200 crossovers."""
    now = datetime.now(IST)
    before_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    windows = hourly_windows(before_today, history_bars)
    keys = _get_instrument_keys(symbols)
    with SessionLocal() as db:
        if get_active_token(db) is None:
            raise NotConnectedError("Reconnect Upstox in JOVADO to download hourly history.")
        with engine.connect() as con:
            rows = con.execute(text("""
                SELECT symbol, ts FROM india.intraday_candles
                WHERE symbol = ANY(:symbols) AND timeframe = '60minute'
                AND source = 'upstox_v3' AND ts BETWEEN :start AND :end
                AND fetched_at >= ts + interval '1 hour' AND fetched_at <= :now
                AND close > 0 AND close < 'Infinity'
            """), {"symbols": list(keys), "start": windows[0], "end": windows[-1], "now": now})
            stored = {}
            for symbol, ts in rows:
                stored.setdefault(symbol, set()).add(ts)
        errors = []
        downloaded = 0
        for symbol, key in keys.items():
            missing = set(windows) - stored.get(symbol, set())
            if not missing:
                continue
            try:
                candles = _fetch_with_retry(db, key, "hours", "1", min(missing).astimezone(IST).date(),
                                            max(missing).astimezone(IST).date())
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in (401, 403):
                    raise NotConnectedError("Upstox declined hourly access. Reconnect and try again.") from None
                errors.append({"symbol": symbol, "status": exc.response.status_code})
            else:
                confirmed = [bar for bar in candles if bar["ts"] in missing
                             and bar["ts"] + HOUR <= now and valid_close(bar["close"]) is not None]
                _store_candles(symbol, "60minute", confirmed)
                downloaded += len(confirmed)
            time.sleep(request_delay)
    return {"mapped": len(keys), "downloaded": downloaded, "errors": errors}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--sma-hours", action="store_true", help="Fetch only the 201 prior full hourly bars")
    parser.add_argument("symbols", nargs="*", default=PILOT_SYMBOLS)
    args = parser.parse_args()
    if args.sma_hours:
        try:
            print(backfill_sma_hours(args.symbols))
        except NotConnectedError as exc:
            parser.exit(1, f"{exc}\n")
    else:
        today = date.today()
        print(run_backfill(args.symbols, from_date=today - timedelta(days=3 * 365), to_date=today))
