"""Collect closed minutes and half-hours for mapped NSE stocks."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from itertools import batched
import logging

import httpx
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from app.db.base import SessionLocal
from app.db.models.intraday_candle import IntradayCandle
from app.domains.market_data.equity_sessions import EquitySessionPolicy
from app.domains.technical_screener.hourly import (
    BULK_HALF_HOUR_TIMEFRAME, BULK_MINUTE_SOURCE, BULK_MINUTE_TIMEFRAME,
    HALF_HOUR, HOUR, IST, MINUTE, hourly_duration, read_hourly_closes, read_hourly_ohlc,
)
from app.domains.technical_screener.universe import stock_universe_rows
from app.engines.data.upstox.candles import NotConnectedError, _auth_headers
from app.engines.data.upstox.quotes import quote_timestamp

logger = logging.getLogger(__name__)
coverage_logger = logging.getLogger("uvicorn.error").getChild("jovado.hourly")
BULK_OHLC_URL = "https://api.upstox.com/v3/market-quote/ohlc"
LEASE_KEY = 748392206
START_DELAY = timedelta(seconds=5)
COVERAGE_TARGET = timedelta(minutes=3)
CAPTURE_WINDOWS = {MINUTE: 2 * MINUTE, HALF_HOUR: COVERAGE_TARGET}
BATCH_SIZE = 50
PARALLEL_BATCHES = 4
WAVE_PAUSE_SECONDS = 0.5
INTERVALS = {MINUTE: ("I1", BULK_MINUTE_TIMEFRAME), HALF_HOUR: ("I30", BULK_HALF_HOUR_TIMEFRAME)}


def mapped_stock_keys(db, day):
    universe = stock_universe_rows(db, day)
    counts = Counter(key for _, key in universe if key)
    # A shared key would make a provider result ambiguous.
    keys = {key: symbol for symbol, key in universe if key and counts[key] == 1}
    return keys, len(universe)


def confirmed_minutes(data, keys, expected, observed, duration=MINUTE):
    if observed < expected + duration:
        return []
    records = {}
    for quote in data.values():
        if not isinstance(quote, dict):
            continue
        symbol = keys.get(quote.get("instrument_token"))
        minute = quote.get("prev_ohlc")
        if not symbol or not isinstance(minute, dict) or quote_timestamp(minute.get("ts")) != expected:
            continue
        try:
            prices = {field: Decimal(str(minute[field])) for field in ("open", "high", "low", "close", "volume")}
        except (KeyError, InvalidOperation):
            continue
        if not all(value.is_finite() and value > 0 for value in prices.values()):
            continue
        if not prices["low"] <= min(prices["open"], prices["close"]) <= max(
            prices["open"], prices["close"]
        ) <= prices["high"]:
            continue
        records[symbol] = {
            **prices, "symbol": symbol, "ts": expected, "fetched_at": observed,
            "timeframe": INTERVALS[duration][1], "source": BULK_MINUTE_SOURCE,
        }
    return list(records.values())


def fetch_confirmed_minutes(client, headers, keys, expected, duration=MINUTE):
    response = client.get(
        BULK_OHLC_URL, headers=headers,
        params={"instrument_key": ",".join(keys), "interval": INTERVALS[duration][0]},
    )
    response.raise_for_status()
    return confirmed_minutes(response.json()["data"], keys, expected, datetime.now(IST), duration)


def collect_batches(client, headers, pending, expected, stop, duration=MINUTE):
    deadline = expected + duration + CAPTURE_WINDOWS[duration]
    records = []
    halted = False
    with ThreadPoolExecutor(max_workers=PARALLEL_BATCHES) as executor:
        for wave in batched(batched(pending.items(), BATCH_SIZE), PARALLEL_BATCHES):
            if stop.is_set() or datetime.now(IST) >= deadline:
                break
            futures = [
                executor.submit(fetch_confirmed_minutes, client, headers, dict(batch), expected, duration)
                for batch in wave
            ]
            for future in futures:
                try:
                    records.extend(future.result())
                except httpx.HTTPStatusError as exc:
                    status = exc.response.status_code
                    logger.warning("NSE stock bulk close batch returned %s", status)
                    halted |= status in (401, 403, 429)
                except (httpx.RequestError, KeyError, ValueError) as exc:
                    logger.warning("NSE stock bulk close batch failed: %s", type(exc).__name__)
            if halted or stop.wait(WAVE_PAUSE_SECONDS):
                break
    return records, halted


def _collect_minute(client, expected, stop, duration):
    with SessionLocal.begin() as db:
        # Separate leases let the terminal minute and the OHLC half-hour
        # collect concurrently, without two API processes duplicating a round.
        lease = LEASE_KEY + int(duration == HALF_HOUR)
        if not db.execute(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": lease}).scalar():
            return False
        keys, universe_count = mapped_stock_keys(db, expected.date())
        if not keys:
            return False
        candle = IntradayCandle
        saved = set(db.scalars(select(candle.symbol).where(
            candle.timeframe == INTERVALS[duration][1], candle.ts == expected,
            candle.symbol.in_(keys.values()),
        )))
        pending = {key: symbol for key, symbol in keys.items() if symbol not in saved}
        if not pending:
            return True
        records, halted = collect_batches(client, _auth_headers(db), pending, expected, stop, duration)
        for batch in batched(records, 500):
            db.execute(insert(candle).values(list(batch)).on_conflict_do_nothing(
                index_elements=[candle.symbol, candle.timeframe, candle.ts],
            ))
        received = len(saved) + len(records)
        logger.info(
            "NSE bulk %s close %s: %d/%d mapped stocks, %d without a unique key",
            INTERVALS[duration][0], expected + duration, received, len(keys), universe_count - len(keys),
        )
        return halted or received == len(keys)


def _session_boundary(now, interval):
    try:
        session = EquitySessionPolicy().resolve("", now.date())
    except ValueError:
        return None
    if hourly_duration(session.opens_at) != HOUR:
        return None
    full_end = session.opens_at + ((session.continuous_close - session.opens_at) // HOUR) * HOUR
    elapsed = min(now, full_end) - session.opens_at
    closed = session.opens_at + (elapsed // interval) * interval
    return closed if closed > session.opens_at else None


def _due_captures(now):
    closed = _session_boundary(now, HALF_HOUR)
    if closed is None:
        return []
    full_close = _session_boundary(now, HOUR)
    intervals = (HALF_HOUR, MINUTE) if closed == full_close else (HALF_HOUR,)
    return [(closed, duration) for duration in intervals
            if START_DELAY <= now - closed < CAPTURE_WINDOWS[duration]]


def _log_coverage(closed):
    deadline = closed + COVERAGE_TARGET
    opened = closed - HOUR
    with SessionLocal() as db:
        symbols = [symbol for symbol, _ in stock_universe_rows(db, closed.date())]
        mapped, _ = mapped_stock_keys(db, closed.date())
        closes = read_hourly_closes(db, symbols, [opened], deadline)
        ohlc = read_hourly_ohlc(db, symbols, [opened], deadline)
    close_ready = sum(opened in closes.get(symbol, {}) for symbol in symbols)
    ohlc_ready = sum(opened in ohlc.get(symbol, {}) for symbol in symbols)
    coverage_logger.info(
        "NSE 1H %s at +180s: OHLC %d/%d, close %d/%d, %d without a unique Upstox key",
        closed.isoformat(), ohlc_ready, len(symbols), close_ready, len(symbols), len(symbols) - len(mapped),
    )


def run_bulk_hourly_close_sync(stop):
    handled = {}
    pending = {}
    reported = None
    with httpx.Client(timeout=5.0) as client, ThreadPoolExecutor(max_workers=2) as executor:
        while not stop.is_set():
            now = datetime.now(IST)
            for duration, (closed, future) in list(pending.items()):
                if not future.done():
                    continue
                del pending[duration]
                try:
                    if future.result():
                        handled[duration] = closed
                except NotConnectedError:
                    handled[duration] = closed
                    logger.warning("NSE stock bulk %s requires an Upstox login", INTERVALS[duration][0])
                except Exception as exc:
                    logger.warning("NSE stock bulk hourly close retry after %s", type(exc).__name__)
            for closed, duration in _due_captures(now):
                if duration not in pending and closed != handled.get(duration):
                    pending[duration] = (closed, executor.submit(
                        _collect_minute, client, closed - duration, stop, duration,
                    ))
            closed = _session_boundary(now, HOUR)
            if closed is not None and closed != reported and COVERAGE_TARGET <= now - closed < COVERAGE_TARGET + MINUTE:
                try:
                    _log_coverage(closed)
                    reported = closed
                except Exception as exc:
                    logger.warning("NSE 1H coverage check failed: %s", type(exc).__name__)
            stop.wait(5)
