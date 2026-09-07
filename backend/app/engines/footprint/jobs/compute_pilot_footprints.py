"""Batch-computes Daily and Weekly footprints for every trading
day/week already backfilled (Phase 2) for the pilot symbol set.

    backend/.venv/bin/python -m app.engines.footprint.jobs.compute_pilot_footprints
"""
from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import text

from app.db.base import engine
from app.engines.data.jobs.upstox_backfill import PILOT_SYMBOLS
from app.engines.footprint.compute import compute_daily_footprint, compute_weekly_footprint

logger = logging.getLogger(__name__)


def _trading_days(symbol: str) -> list[date]:
    with engine.connect() as con:
        rows = con.execute(
            text(
                "SELECT DISTINCT ts::date FROM india.intraday_candles "
                "WHERE symbol = :symbol AND timeframe = '1minute' ORDER BY 1"
            ),
            {"symbol": symbol},
        ).fetchall()
    return [r[0] for r in rows]


def _week_starts(symbol: str) -> list[date]:
    """Mondays of every ISO week that has at least one 60-minute candle."""
    with engine.connect() as con:
        rows = con.execute(
            text(
                "SELECT DISTINCT date_trunc('week', ts)::date FROM india.intraday_candles "
                "WHERE symbol = :symbol AND timeframe = '60minute' ORDER BY 1"
            ),
            {"symbol": symbol},
        ).fetchall()
    return [r[0] for r in rows]


def run(symbols: list[str] | None = None) -> dict:
    symbols = symbols or PILOT_SYMBOLS
    summary = {
        "symbols_processed": 0,
        "daily_computed": 0, "daily_by_quality": {},
        "weekly_computed": 0, "weekly_by_quality": {},
    }

    for symbol in symbols:
        days = _trading_days(symbol)
        for day in days:
            quality = compute_daily_footprint(symbol, day)
            summary["daily_by_quality"][quality] = summary["daily_by_quality"].get(quality, 0) + 1
            summary["daily_computed"] += 1

        weeks = _week_starts(symbol)
        for week_start in weeks:
            quality = compute_weekly_footprint(symbol, week_start)
            summary["weekly_by_quality"][quality] = summary["weekly_by_quality"].get(quality, 0) + 1
            summary["weekly_computed"] += 1

        summary["symbols_processed"] += 1
        logger.info("%s: %d trading days, %d weeks computed", symbol, len(days), len(weeks))

    logger.info("footprint compute complete: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run())
