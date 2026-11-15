"""Fill missing 15-minute opening ranges for priority NSE cash stocks."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from itertools import batched
import logging
from types import SimpleNamespace
from urllib.parse import quote

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert

from app.db.base import SessionLocal
from app.db.models.intraday_candle import IntradayCandle as Candle
from app.domains.market_data.equity_sessions import EquitySessionPolicy, IST
from app.domains.technical_screener.ohlc import valid_ohlc
from app.engines.data.upstox.candles import (
    INTRADAY_CANDLE_URL, NotConnectedError, _auth_headers, _parse_candles,
)
from app.services.bulk_hourly_close_sync import mapped_stock_keys

logger = logging.getLogger(__name__)
OPENING_RANGE_DURATION = timedelta(minutes=15)
OPENING_RANGE_SETTLE_DELAY = timedelta(minutes=1)
OPENING_RANGE_TIMEFRAME = "15minute"
PRIORITY_LIMIT = 300
LEASE_KEY = 748392208


def opening_range_record(rows, symbol, opened, observed):
    if observed < opened + OPENING_RANGE_DURATION + OPENING_RANGE_SETTLE_DELAY:
        return None
    for row in rows:
        if row["ts"] != opened:
            continue
        try:
            values = {key: Decimal(str(row[key])) for key in ("open", "high", "low", "close", "volume")}
        except (InvalidOperation, KeyError, TypeError):
            return None
        if not values["volume"].is_finite() or values["volume"] <= 0 or not valid_ohlc(SimpleNamespace(**values)):
            return None
        return dict(symbol=symbol, timeframe=OPENING_RANGE_TIMEFRAME, ts=opened,
                    fetched_at=observed, source="upstox_v3", **values)
    return None


def _missing_priority_keys(db, opened):
    from app.services.live_market_collector import load_plan

    keys, _ = mapped_stock_keys(db, opened.date())
    priority = [key for key in load_plan()["full"] if key in keys][:PRIORITY_LIMIT]
    symbols = [keys[key] for key in priority]
    available = set(db.scalars(select(Candle.symbol).where(
        Candle.symbol.in_(symbols), Candle.timeframe == OPENING_RANGE_TIMEFRAME,
        Candle.source == "upstox_v3", Candle.ts == opened,
        Candle.fetched_at >= opened + OPENING_RANGE_DURATION + OPENING_RANGE_SETTLE_DELAY,
    )))
    available.update(db.scalars(select(Candle.symbol).where(
        Candle.symbol.in_(symbols), Candle.timeframe == "1minute", Candle.source == "upstox_v3",
        Candle.ts >= opened, Candle.ts < opened + OPENING_RANGE_DURATION,
        Candle.ts == func.date_trunc("minute", Candle.ts),
        Candle.fetched_at >= Candle.ts + timedelta(minutes=1),
        Candle.low > 0, Candle.high < float("inf"),
        Candle.open.between(Candle.low, Candle.high), Candle.close.between(Candle.low, Candle.high),
        Candle.volume >= 0, Candle.volume < float("inf"),
    ).group_by(Candle.symbol).having(func.count() == 15, func.max(Candle.volume) > 0)))
    return [(key, keys[key]) for key in priority if keys[key] not in available]


def _fetch_opening_range(client, headers, item, opened):
    key, symbol = item
    url = INTRADAY_CANDLE_URL.format(instrument_key=quote(key, safe=""), unit="minutes", interval="15")
    rows = _parse_candles(client.get(url, headers=headers))
    return opening_range_record(rows, symbol, opened, datetime.now(IST))


def _save_opening_ranges(rows, opened):
    if not rows:
        return
    cutoff = opened + OPENING_RANGE_DURATION + OPENING_RANGE_SETTLE_DELAY
    statement = insert(Candle).values(rows)
    with SessionLocal.begin() as db:
        db.execute(statement.on_conflict_do_update(
            index_elements=[Candle.symbol, Candle.timeframe, Candle.ts],
            set_={key: getattr(statement.excluded, key)
                  for key in ("open", "high", "low", "close", "volume", "fetched_at")},
            where=(Candle.source == "upstox_v3") & (Candle.fetched_at < cutoff),
        ))


def _sync_opening_ranges(client, opened, stop):
    with SessionLocal.begin() as db:
        if not db.execute(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LEASE_KEY}).scalar():
            return False
        headers = _auth_headers(db)
        pending = _missing_priority_keys(db, opened)
        deadline = EquitySessionPolicy().resolve("", opened.date()).continuous_close
        with ThreadPoolExecutor(max_workers=3) as executor:
            for batch in batched(pending, 3):
                if stop.is_set() or datetime.now(IST) >= deadline:
                    return False
                futures = [executor.submit(_fetch_opening_range, client, headers, item, opened) for item in batch]
                bars = []
                throttled = False
                for future in futures:
                    try:
                        if bar := future.result():
                            bars.append(bar)
                    except httpx.HTTPStatusError as exc:
                        throttled |= exc.response.status_code in (401, 403, 429)
                    except (httpx.RequestError, KeyError, TypeError, ValueError):
                        logger.debug("Opening range unavailable for a priority stock", exc_info=True)
                _save_opening_ranges(bars, opened)
                if throttled or stop.wait(0.75):
                    return False
        return True


def run_opening_range_sync(stop):
    handled = None
    with httpx.Client(timeout=5) as client:
        while not stop.is_set():
            now = datetime.now(IST)
            wait_seconds = 5
            try:
                session = EquitySessionPolicy().resolve("", now.date())
                first_attempt = session.opens_at + OPENING_RANGE_DURATION + OPENING_RANGE_SETTLE_DELAY
                if handled != now.date() and first_attempt <= now < session.continuous_close:
                    wait_seconds = 60
                    if _sync_opening_ranges(client, session.opens_at, stop):
                        handled = now.date()
            except (ValueError, NotConnectedError):
                wait_seconds = 60
            except Exception:
                logger.warning("Opening range backfill failed; will retry", exc_info=True)
                wait_seconds = 60
            stop.wait(wait_seconds)
