"""Maintain the SMA candle store while the JOVADO backend is running."""
from datetime import datetime, timedelta
import logging

import httpx
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.base import SessionLocal, engine
from app.domains.technical_screener.hourly import (
    HOUR, IST, MINUTE, NATIVE_HOURLY_SETTLE_DELAY,
    hourly_close, hourly_duration, hourly_windows, read_hourly_closes, read_hourly_ohlc,
)
from app.domains.technical_screener.sma import valid_close
from app.engines.data.jobs.upstox_backfill import _store_candles
from app.engines.data.upstox.auth import get_active_token
from app.engines.data.upstox.candles import fetch_historical_candles, fetch_intraday_candles

logger = logging.getLogger(__name__)
LEASE_KEY = 748392205
HISTORY_BARS = 300
REQUEST_PAUSE = 1.15


def mapped_stocks(db):
    return db.execute(text("""
        SELECT s.symbol, s.upstox_instrument_key, s.listed
        FROM india.nse_symbols s
        LEFT JOIN india.prices p ON p.symbol=s.symbol AND p.date=(SELECT max(date) FROM india.prices)
        WHERE s.upstox_instrument_key IS NOT NULL AND s.retired_on IS NULL
        ORDER BY p.close*p.volume DESC NULLS LAST, s.symbol
    """)).all()


def confirmed_muhurat_bar(rows, opened, observed):
    """Aggregate only the verified common continuous window."""
    if hourly_close(opened) > observed:
        return None
    stamps = [opened + i * MINUTE for i in range(int(hourly_duration(opened) / MINUTE))]
    expected = set(stamps)
    minutes = {row["ts"]: row for row in rows if row["ts"] in expected}
    if minutes.keys() != expected:
        return None
    ordered = [minutes[stamp] for stamp in stamps]
    if any(valid_close(row[key]) is None for row in ordered for key in ("open", "high", "low", "close")):
        return None
    return {
        "ts": opened, "open": ordered[0]["open"], "close": ordered[-1]["close"],
        "high": max(row["high"] for row in ordered), "low": min(row["low"] for row in ordered),
        "volume": sum(row["volume"] for row in ordered),
    }


def plan_requests(windows, available, stocks, attempts, now):
    today = now.date()
    tasks = []
    for symbol, key, listed in stocks:
        missing = [
            stamp for stamp in windows
            if (listed is None or stamp.date() >= listed) and stamp not in available.get(symbol, {})
        ]
        regular_history = [stamp for stamp in missing if stamp.date() < today and hourly_duration(stamp) == HOUR]
        jobs = []
        if regular_history:
            jobs.append(("history", regular_history[-1].date(), regular_history))
        jobs.extend(("muhurat", stamp.date(), [stamp]) for stamp in missing if hourly_duration(stamp) != HOUR)
        today_hours = [stamp for stamp in missing if stamp.date() == today and hourly_duration(stamp) == HOUR]
        if today_hours:
            jobs.append(("intraday", today_hours[-1], today_hours))
        for kind, target, stamps in jobs:
            attempt_key = (symbol, kind)
            previous_target, tried_at = attempts.get(attempt_key, (None, None))
            if tried_at and (
                (previous_target == target and tried_at.date() == today)
                or now - tried_at < timedelta(minutes=5)
            ):
                continue
            # A new hour may arrive before an all-stock round has finished.
            # Prefer symbols that have been waiting longest for a same-day fetch.
            priority = 0 if stamps[-1].date() == today else 1
            tasks.append((priority, tried_at or datetime.min.replace(tzinfo=IST), symbol, key, kind, target, stamps))
    return sorted(tasks, key=lambda item: item[:2])


def sync_request(symbol, key, kind, stamps, now):
    with SessionLocal() as db:
        if kind == "intraday":
            rows = fetch_intraday_candles(db, key, "hours", "1")
        elif kind == "muhurat":
            day = stamps[0].date()
            rows = (fetch_intraday_candles(db, key, "minutes", "1") if day == now.date()
                    else fetch_historical_candles(db, key, "minutes", "55", day, day))
        else:
            rows = fetch_historical_candles(db, key, "hours", "1", stamps[0].date(), stamps[-1].date())
    if kind == "muhurat":
        opened = stamps[0]
        if opened.date() == now.date():
            bar = confirmed_muhurat_bar(rows, opened, now)
        else:
            # Upstox publishes a native historical 55-minute candle from
            # the session open, separate from the later closing trades.
            bar = next((row for row in rows if row["ts"] == opened
                        and hourly_close(opened) <= now
                        and all(valid_close(row[field]) is not None for field in ("open", "high", "low", "close"))
                        and row["low"] <= min(row["open"], row["close"])
                        <= max(row["open"], row["close"]) <= row["high"]
                        and row["volume"] >= 0), None)
        if bar:
            _store_candles(symbol, "55minute", [bar])
            return 1
        return 0
    needed = set(stamps)
    confirmed = [
        row for row in rows
        if row["ts"] in needed and hourly_close(row["ts"]) <= now and valid_close(row["close"]) is not None
    ]
    _store_candles(symbol, "60minute", confirmed)
    return len(confirmed)


def _sync_loop(stop, lease):
    attempts = {}
    while not stop.is_set():
        now = datetime.now(IST)
        try:
            lease.execute(text("SELECT 1"))
            windows = hourly_windows(now - NATIVE_HOURLY_SETTLE_DELAY, HISTORY_BARS)
            with SessionLocal() as db:
                if not get_active_token(db):
                    stop.wait(60)
                    continue
                stocks = mapped_stocks(db)
                symbols = [row.symbol for row in stocks]
                available = read_hourly_closes(db, symbols, windows, now, minute_fallback=False)
                # A close alone is enough for SMA/RSI. Keep the native
                # recovery queue active until the full OHLC is available.
                latest = [stamp for stamp in windows if stamp.date() == now.date()]
                for symbol, history in read_hourly_ohlc(db, symbols, latest, now).items():
                    available[symbol].update(history)
            tasks = plan_requests(windows, available, stocks, attempts, now)
            if not tasks:
                stop.wait(60)
                continue
            for _, _, symbol, key, kind, target, stamps in tasks:
                if stop.is_set() or datetime.now(IST) - now >= timedelta(minutes=5):
                    break  # Replan as a new candle or trading date arrives.
                try:
                    written = sync_request(symbol, key, kind, stamps, now)
                except httpx.HTTPStatusError as exc:
                    code = exc.response.status_code
                    if code in (401, 403, 429) or code >= 500:
                        stop.wait(300 if code == 429 else 60)
                        break
                    logger.info("Hourly SMA provider returned %s for %s", code, symbol)
                else:
                    # Provider finalization can lag the clock. Retry incomplete
                    # current-session data on a later round, without monopolizing it.
                    if written < len(stamps) and stamps[-1].date() == now.date():
                        attempts[symbol, kind] = (None, now)
                        if stop.wait(REQUEST_PAUSE):
                            break
                        continue
                attempts[symbol, kind] = (target, now)
                if stop.wait(REQUEST_PAUSE):
                    break
        except SQLAlchemyError:
            raise  # Reacquire the lease after a database restart.
        except Exception as exc:
            logger.warning("Hourly SMA sync will retry after %s", type(exc).__name__)
            stop.wait(60)


def run_hourly_sync(stop):
    while not stop.is_set():
        try:
            with engine.connect() as lease:
                if lease.execute(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LEASE_KEY}).scalar():
                    logger.info("Hourly SMA sync acquired its database lease")
                    _sync_loop(stop, lease)
        except Exception as exc:
            logger.warning("Hourly SMA sync lease unavailable after %s", type(exc).__name__)
        stop.wait(30)
