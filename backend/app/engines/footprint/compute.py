"""Orchestrates one symbol/session's footprint: reads raw candles
(india.intraday_candles), classifies + aggregates + computes imbalances,
and upserts into india.footprint_candles / footprint_levels.

Daily uses 1-minute intrabars (one footprint per trading day). Weekly
uses 60-minute intrabars (one footprint per trading week) -- same
classify/aggregate/imbalance code, matching TradingView's own documented
hierarchy (master prompt sec 7): "Daily -> 1-minute intrabars, Weekly ->
60-minute intrabars."

Master prompt sec 24 (data quality) is applied to both: each computed
candle gets a data_quality status based on how many of the session's
expected intrabars actually exist, plus a `warnings` list flagging
structurally odd bars (e.g. the real 2024-06-25 NSE pre-open-auction case
found in Phase 2, where a bar's open falls outside its own high/low
range) -- annotated, never silently dropped, per "preserve raw data."
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.footprint_candle import FootprintCandle
from app.db.models.footprint_level import FootprintLevel
from app.engines.footprint.aggregate import aggregate_footprint
from app.engines.footprint.classify import classify_intrabars
from app.engines.footprint.imbalance import compute_imbalances
from app.engines.footprint.rows import default_row_size

ENGINE_VERSION = "footprint-v1"
EXPECTED_INTRABARS_1MIN = 375   # 09:15-15:29 IST, one bar/minute, full session
EXPECTED_INTRABARS_60MIN_WEEK = 35  # ~5 trading days x 7 hourly bars/day
IMBALANCE_THRESHOLD_PCT = 300.0
STACKED_MIN_LEVELS = 3
VALUE_AREA_PCT = 70.0


def _load_intrabars(symbol: str, intrabar_timeframe: str, start: date, end: date) -> list[dict]:
    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT ts, open, high, low, close, volume FROM india.intraday_candles
                WHERE symbol = :symbol AND timeframe = :tf AND ts::date BETWEEN :start AND :end
                ORDER BY ts
                """
            ),
            {"symbol": symbol, "tf": intrabar_timeframe, "start": start, "end": end},
        ).fetchall()
    return [
        {"ts": r[0], "open": float(r[1]), "high": float(r[2]), "low": float(r[3]),
         "close": float(r[4]), "volume": float(r[5])}
        for r in rows
    ]


def _prior_close(symbol: str, intrabar_timeframe: str, before: date) -> float | None:
    with engine.connect() as con:
        row = con.execute(
            text(
                """
                SELECT close FROM india.intraday_candles
                WHERE symbol = :symbol AND timeframe = :tf AND ts::date < :before
                ORDER BY ts DESC LIMIT 1
                """
            ),
            {"symbol": symbol, "tf": intrabar_timeframe, "before": before},
        ).fetchone()
    return float(row[0]) if row else None


def _data_quality(intrabar_count: int, expected: int) -> str:
    if intrabar_count == 0:
        return "insufficient_data"
    ratio = intrabar_count / expected
    if ratio >= 0.95:
        return "complete"
    if ratio >= 0.30:
        return "partial"
    return "insufficient_data"


def _find_warnings(bars: list[dict]) -> list[dict]:
    return [
        {"ts": bar["ts"].isoformat(), "issue": "open_outside_high_low"}
        for bar in bars
        if bar["open"] > bar["high"] or bar["open"] < bar["low"]
    ]


def _compute_and_store(
    symbol: str, timeframe: str, date_key: date, bars: list[dict], prior_close: float | None, expected_intrabars: int
) -> str:
    """timeframe: 'daily' | 'weekly' (the FOOTPRINT candle's own timeframe,
    not the intrabar source). Returns the resulting data_quality status
    ('complete' / 'partial' / 'insufficient_data' / 'no_data')."""
    intrabar_count = len(bars)
    if intrabar_count == 0:
        return "no_data"

    opens = [b["open"] for b in bars]
    closes = [b["close"] for b in bars]
    volumes = [b["volume"] for b in bars]

    labels = classify_intrabars(opens, closes, prior_close=prior_close)
    row_size = default_row_size(closes[-1])
    result = aggregate_footprint(closes, volumes, labels, row_size, value_area_pct=VALUE_AREA_PCT)
    imbalances = compute_imbalances(result.levels, IMBALANCE_THRESHOLD_PCT, STACKED_MIN_LEVELS)

    data_quality = _data_quality(intrabar_count, expected_intrabars)
    warnings = _find_warnings(bars)
    now = datetime.now(tz=timezone.utc)

    candle_row = {
        "symbol": symbol, "timeframe": timeframe, "date": date_key,
        "open": opens[0], "high": max(b["high"] for b in bars), "low": min(b["low"] for b in bars),
        "close": closes[-1], "volume": sum(volumes),
        "buy_volume": result.buy_volume, "sell_volume": result.sell_volume,
        "delta": result.delta, "delta_pct": result.delta_pct,
        "max_positive_delta": result.max_positive_delta, "max_negative_delta": result.max_negative_delta,
        "poc": result.poc, "vah": result.vah, "val": result.val,
        "value_area_volume": result.value_area_volume, "value_area_pct": result.value_area_pct,
        "session_cvd": result.session_cvd, "row_size": row_size,
        "imbalance_threshold_pct": IMBALANCE_THRESHOLD_PCT, "stacked_min_levels": STACKED_MIN_LEVELS,
        "intrabar_count": intrabar_count, "expected_intrabar_count": expected_intrabars,
        "data_quality": data_quality, "warnings": warnings,
        "engine_version": ENGINE_VERSION, "computed_at": now,
    }

    level_rows = [
        {
            "symbol": symbol, "timeframe": timeframe, "date": date_key, "price_level": level.price_level,
            "buy_volume": level.buy_volume, "sell_volume": level.sell_volume,
            "total_volume": level.total_volume, "delta": level.delta,
            "buy_pct": level.buy_pct, "sell_pct": level.sell_pct,
            "buy_imbalance": imbalances[level.price_level].buy_imbalance,
            "sell_imbalance": imbalances[level.price_level].sell_imbalance,
            "stacked_buy": imbalances[level.price_level].stacked_buy,
            "stacked_sell": imbalances[level.price_level].stacked_sell,
        }
        for level in result.levels.values()
    ]

    with engine.begin() as con:
        candle_stmt = pg_insert(FootprintCandle).values(candle_row)
        candle_stmt = candle_stmt.on_conflict_do_update(
            index_elements=["symbol", "timeframe", "date"],
            set_={k: candle_stmt.excluded[k] for k in candle_row if k not in ("symbol", "timeframe", "date")},
        )
        con.execute(candle_stmt)

        con.execute(
            text("DELETE FROM india.footprint_levels WHERE symbol=:symbol AND timeframe=:tf AND date=:date_key"),
            {"symbol": symbol, "tf": timeframe, "date_key": date_key},
        )
        if level_rows:
            con.execute(pg_insert(FootprintLevel).values(level_rows))

    return data_quality


def compute_daily_footprint(symbol: str, day: date) -> str:
    bars = _load_intrabars(symbol, "1minute", day, day)
    prior_close = _prior_close(symbol, "1minute", day)
    return _compute_and_store(symbol, "daily", day, bars, prior_close, EXPECTED_INTRABARS_1MIN)


def compute_weekly_footprint(symbol: str, week_start: date) -> str:
    """week_start must be a Monday. The footprint is stored keyed by the
    week's last trading day actually present in the data (or week_start +
    4 if none, for the 'no_data' case) -- matches weekly OHLC candles
    being anchored at session end, same convention as daily's `date`."""
    week_end = week_start + timedelta(days=4)  # Friday
    bars = _load_intrabars(symbol, "60minute", week_start, week_end)
    date_key = bars[-1]["ts"].date() if bars else week_end
    prior_close = _prior_close(symbol, "60minute", week_start)
    return _compute_and_store(symbol, "weekly", date_key, bars, prior_close, EXPECTED_INTRABARS_60MIN_WEEK)
