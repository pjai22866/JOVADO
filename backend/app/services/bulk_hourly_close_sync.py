"""Collect the final closed minute of regular hours for mapped NSE stocks."""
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
from app.domains.technical_screener.hourly import (
    BULK_MINUTE_SOURCE, BULK_MINUTE_TIMEFRAME, HOUR, IST, MINUTE,
    hourly_close, hourly_duration, hourly_windows,
)
from app.domains.technical_screener.universe import stock_universe_rows
from app.engines.data.upstox.candles import NotConnectedError, _auth_headers
from app.engines.data.upstox.quotes import quote_timestamp

logger = logging.getLogger(__name__)
BULK_OHLC_URL = "https://api.upstox.com/v3/market-quote/ohlc"
LEASE_KEY = 748392206
START_DELAY = timedelta(seconds=5)
CAPTURE_WINDOW = timedelta(minutes=2)
BATCH_SIZE = 50
PARALLEL_BATCHES = 4
WAVE_PAUSE_SECONDS = 0.5


def mapped_stock_keys(db, day):
    universe = stock_universe_rows(db, day)
    counts = Counter(key for _, key in universe if key)
    # A shared key would make a provider result ambiguous.
    keys = {key: symbol for symbol, key in universe if key and counts[key] == 1}
    return keys, len(universe)


def confirmed_minutes(data, keys, expected, observed):
    if observed < expected + MINUTE:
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
            "timeframe": BULK_MINUTE_TIMEFRAME, "source": BULK_MINUTE_SOURCE,
        }
    return list(records.values())


def fetch_confirmed_minutes(client, headers, keys, expected):
    response = client.get(
        BULK_OHLC_URL, headers=headers,
        params={"instrument_key": ",".join(keys), "interval": "I1"},
    )
    response.raise_for_status()
    return confirmed_minutes(response.json()["data"], keys, expected, datetime.now(IST))


def collect_batches(client, headers, pending, expected, stop):
    deadline = expected + MINUTE + CAPTURE_WINDOW
    records = []
    halted = False
    with ThreadPoolExecutor(max_workers=PARALLEL_BATCHES) as executor:
        for wave in batched(batched(pending.items(), BATCH_SIZE), PARALLEL_BATCHES):
            if stop.is_set() or datetime.now(IST) >= deadline:
                break
            futures = [
                executor.submit(fetch_confirmed_minutes, client, headers, dict(batch), expected)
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


def _collect_minute(client, expected, stop):
    with SessionLocal.begin() as db:
        if not db.execute(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LEASE_KEY}).scalar():
            return False
        keys, universe_count = mapped_stock_keys(db, expected.date())
        if not keys:
            return False
        candle = IntradayCandle
        saved = set(db.scalars(select(candle.symbol).where(
            candle.timeframe == BULK_MINUTE_TIMEFRAME, candle.ts == expected,
            candle.symbol.in_(keys.values()),
        )))
        pending = {key: symbol for key, symbol in keys.items() if symbol not in saved}
        if not pending:
            return True
        records, halted = collect_batches(client, _auth_headers(db), pending, expected, stop)
        for batch in batched(records, 500):
            db.execute(insert(candle).values(list(batch)).on_conflict_do_nothing(
                index_elements=[candle.symbol, candle.timeframe, candle.ts],
            ))
        received = len(saved) + len(records)
        logger.info(
            "NSE bulk hourly close %s: %d/%d mapped stocks, %d without a unique key",
            expected + MINUTE, received, len(keys), universe_count - len(keys),
        )
        return halted or received == len(keys)


def run_bulk_hourly_close_sync(stop):
    handled = None
    with httpx.Client(timeout=5.0) as client:
        while not stop.is_set():
            now = datetime.now(IST)
            try:
                windows = hourly_windows(now, 1)
                if windows:
                    opened = windows[-1]
                    closed = hourly_close(opened)
                    if (
                        closed != handled and hourly_duration(opened) == HOUR
                        and START_DELAY <= now - closed < CAPTURE_WINDOW
                        and _collect_minute(client, closed - MINUTE, stop)
                    ):
                        handled = closed
            except NotConnectedError:
                pass  # The hourly history worker resumes when Upstox is connected.
            except Exception as exc:
                logger.warning("NSE stock bulk hourly close retry after %s", type(exc).__name__)
            stop.wait(8)
