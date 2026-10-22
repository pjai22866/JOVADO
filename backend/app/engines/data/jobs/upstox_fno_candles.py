"""Independent, canonical F&O underlying candle refresh.

The existing `india.fo_candles` table is already the one used by JOVADO's
15-minute and 1-hour F&O charts. This job refreshes that *same* table from
Upstox V3 after market close, keyed by (symbol, timeframe, timestamp), so a
retry cannot make duplicates and a second parallel candle store is never
created. The old SQLite candles remain historical fallback only.

It is intentionally source-aware:
* the F&O universe and instrument keys come together from Upstox's BOD master;
* a valid stored Upstox token is required; no replacement provider is guessed;
* every fetched date/timeframe is counted again from PostgreSQL before the run
  is marked completed; partial results remain visible as PARTIAL, never fresh.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, time as clock_time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import SessionLocal
from app.db.models.fo import FoCandle
from app.db.models.market_refresh_run import MarketRefreshRun
from app.engines.data.upstox.auth import get_active_token
from app.engines.data.upstox.candles import NotConnectedError, fetch_intraday_candles, fetch_historical_candles
from app.engines.data.upstox.instruments import fetch_nse_fno_underlying_instrument_keys
from app.services.market_data_freshness import latest_completed_market_date


logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")
PIPELINE_KEY = "fno_candle_refresh"
TIMEFRAMES = (
    ("15m", "minutes", "15"),
    ("1h", "hours", "1"),
)
REQUEST_DELAY_SECONDS = 0.20
MAX_RETRIES = 2


def _target_session_date(now: datetime) -> date:
    """The job is only scheduled after close; manual callers use local date."""
    return now.astimezone(IST).date()


def _record_run(*, market_date: date, status: str, summary: dict, error: str | None = None) -> None:
    try:
        with SessionLocal() as db:
            db.add(
                MarketRefreshRun(
                    run_id=str(uuid4()),
                    pipeline_key=PIPELINE_KEY,
                    market_date=market_date,
                    status=status,
                    started_at=datetime.now(IST),
                    completed_at=datetime.now(IST),
                    summary=summary,
                    error=error,
                )
            )
            db.commit()
    except Exception:
        logger.exception("F&O candle refresh: could not persist audit record")


def _already_completed(market_date: date) -> bool:
    with SessionLocal() as db:
        row = db.scalar(
            select(MarketRefreshRun.run_id)
            .where(
                MarketRefreshRun.pipeline_key == PIPELINE_KEY,
                MarketRefreshRun.market_date == market_date,
                MarketRefreshRun.status == "COMPLETED",
            )
            .limit(1)
        )
    return row is not None


def _current_session_bars(raw_bars: list[dict], market_date: date) -> list[dict]:
    """Validate timestamps and de-duplicate a provider response before write."""
    by_timestamp: dict[datetime, dict] = {}
    for bar in raw_bars:
        timestamp = bar.get("ts")
        if not isinstance(timestamp, datetime) or timestamp.tzinfo is None:
            raise ValueError("Upstox candle timestamp is missing timezone information")
        if timestamp.astimezone(IST).date() != market_date:
            continue
        by_timestamp[timestamp] = bar
    return [by_timestamp[key] for key in sorted(by_timestamp)]


def _upsert_bars(symbol: str, timeframe: str, bars: list[dict]) -> int:
    if not bars:
        return 0
    rows = [
        {
            "symbol": symbol,
            "timeframe": timeframe,
            "ts": bar["ts"],
            "open": bar["open"],
            "high": bar["high"],
            "low": bar["low"],
            "close": bar["close"],
            "volume": bar["volume"],
            # Equity candles do not carry reliable futures OI. Preserve any
            # existing legacy OI instead of replacing it with a fabricated 0.
            "oi": None,
        }
        for bar in bars
    ]
    statement = pg_insert(FoCandle).values(rows)
    statement = statement.on_conflict_do_update(
        index_elements=[FoCandle.symbol, FoCandle.timeframe, FoCandle.ts],
        set_={
            "open": statement.excluded.open,
            "high": statement.excluded.high,
            "low": statement.excluded.low,
            "close": statement.excluded.close,
            "volume": statement.excluded.volume,
            "oi": FoCandle.oi,
        },
    )
    with SessionLocal() as db:
        db.execute(statement)
        db.commit()
    return len(rows)


def _stored_count(symbol: str, timeframe: str, market_date: date) -> int:
    start = datetime.combine(market_date, clock_time.min, tzinfo=IST)
    end = start + timedelta(days=1)
    with SessionLocal() as db:
        return int(
            db.scalar(
                select(func.count())
                .select_from(FoCandle)
                .where(
                    FoCandle.symbol == symbol,
                    FoCandle.timeframe == timeframe,
                    FoCandle.ts >= start,
                    FoCandle.ts < end,
                )
            )
            or 0
        )


def _fetch_with_retry(db, instrument_key: str, unit: str, interval: str, *, historical_date: date | None = None) -> list[dict]:
    for attempt in range(MAX_RETRIES):
        try:
            if historical_date is not None:
                return fetch_historical_candles(db, instrument_key, unit, interval, historical_date, historical_date)
            return fetch_intraday_candles(db, instrument_key, unit, interval)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429 and attempt < MAX_RETRIES - 1:
                time.sleep(2 ** (attempt + 1))
                continue
            raise
    return []  # Defensive: the loop either returns or raises.


def run_fno_candle_refresh(*, now: datetime | None = None, force: bool = False) -> dict:
    """Refresh 15m and 1h candles for every current F&O equity underlying."""
    now = now or datetime.now(IST)
    market_date, note = latest_completed_market_date(now)
    if market_date is None:
        return {"status": "WAITING_FOR_COMPLETED_SESSION", "reason": note}
    historical_date = market_date if market_date < now.astimezone(IST).date() else None
    if not force and _already_completed(market_date):
        return {
            "status": "ALREADY_FRESH",
            "market_date": market_date.isoformat(),
            "reason": "A verified F&O candle refresh already exists for this session.",
        }

    with SessionLocal() as token_db:
        if get_active_token(token_db) is None:
            result = {
                "status": "TOKEN_REQUIRED",
                "market_date": market_date.isoformat(),
                "reason": "Upstox login is required before F&O candles can be refreshed.",
            }
            _record_run(market_date=market_date, status="TOKEN_REQUIRED", summary=result)
            return result

    try:
        instruments = fetch_nse_fno_underlying_instrument_keys()
    except Exception as exc:
        result = {
            "status": "FAILED",
            "market_date": market_date.isoformat(),
            "reason": f"Could not load the provider-confirmed F&O universe: {type(exc).__name__}",
        }
        _record_run(market_date=market_date, status="FAILED", summary=result, error=str(exc)[:500])
        return result

    if not instruments:
        result = {
            "status": "FAILED",
            "market_date": market_date.isoformat(),
            "reason": "The provider-confirmed F&O universe was empty.",
        }
        _record_run(market_date=market_date, status="FAILED", summary=result)
        return result

    summary: dict = {
        "market_date": market_date.isoformat(),
        "source": "upstox_v3_historical" if historical_date else "upstox_v3_intraday",
        "expected_symbols": len(instruments),
        "timeframes": [item[0] for item in TIMEFRAMES],
        "stored_rows": 0,
        "verified_pairs": 0,
        "empty_pairs": 0,
        "errors": [],
    }
    with SessionLocal() as fetch_db:
        for symbol, instrument_key in instruments.items():
            for timeframe, unit, interval in TIMEFRAMES:
                try:
                    bars = _current_session_bars(
                        _fetch_with_retry(fetch_db, instrument_key, unit, interval, historical_date=historical_date), market_date
                    )
                    if not bars:
                        summary["empty_pairs"] += 1
                        summary["errors"].append({"symbol": symbol, "timeframe": timeframe, "reason": "no_current_session_bars"})
                        continue
                    summary["stored_rows"] += _upsert_bars(symbol, timeframe, bars)
                    stored = _stored_count(symbol, timeframe, market_date)
                    if stored < len(bars):
                        summary["errors"].append({
                            "symbol": symbol,
                            "timeframe": timeframe,
                            "reason": f"verification_shortfall: stored={stored}, fetched={len(bars)}",
                        })
                    else:
                        summary["verified_pairs"] += 1
                except NotConnectedError:
                    result = {
                        **summary,
                        "status": "TOKEN_REQUIRED",
                        "reason": "Upstox token expired during the F&O candle refresh.",
                    }
                    _record_run(market_date=market_date, status="TOKEN_REQUIRED", summary=result)
                    return result
                except Exception as exc:
                    logger.warning("F&O candle refresh failed for %s/%s: %s", symbol, timeframe, exc)
                    summary["errors"].append({"symbol": symbol, "timeframe": timeframe, "reason": type(exc).__name__})
                time.sleep(REQUEST_DELAY_SECONDS)

    expected_pairs = len(instruments) * len(TIMEFRAMES)
    status = "COMPLETED" if summary["verified_pairs"] == expected_pairs else "PARTIAL"
    result = {**summary, "status": status, "expected_pairs": expected_pairs}
    _record_run(market_date=market_date, status=status, summary=result)
    return result


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_fno_candle_refresh())
