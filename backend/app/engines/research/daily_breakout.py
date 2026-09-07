"""Daily Breakout scan -- a direct port of TAOS's my_scanners.py::
scan_daily_breakout (SCANNER_REGISTRY["Daily Breakout"]). Decision logic
(20-trading-day close-high breakout, above-average volume, liquidity
floor) is unchanged from the original; only the database mechanics
differ (SQLite -> Postgres) plus the same universe substitution Inside
Bar made: get_etf_excluded_symbols() instead of TAOS's own _is_etf()
blocklist -- a universe/database-mechanics change, not a change to
Daily Breakout's own logic.

Original conditions, preserved exactly:
  - trailing window of up to 25 rows per symbol, need >= 21
  - mean volume of the trailing 20 rows (including today) >= min_vol,
    default 1,000,000 (TAOS's own global MIN_VOL)
  - h20 = max close of the 20 rows BEFORE today (excludes today)
  - vol20 = mean volume of those same 20 prior rows (excludes today)
  - today.close > h20 (strict)
  - today.volume > vol20 (strict)
Output rows carry vol_x_avg = today.volume / vol20; sorted by
vol_x_avg descending, same as TAOS's own scan_daily_breakout.

Loads full history, not a bounded calendar window (changed 2026-09-01).
The original 60-day bounded window assumed the 21 rows before today
always fall within 60 calendar days, which fails for a stock resuming
after a multi-month trading halt -- live re-verification found KOPRAN
and STLNETWORK (each freshly synced, each resuming after a 3+ month
gap) silently dropped by the bounded window despite qualifying under
TAOS's own full-history scan. Same root cause as big_movers.py and
consolidation_21d.py's fixes.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.daily_breakout_alert import DailyBreakoutAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

DAILY_BREAKOUT_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_VOL = 1_000_000  # matches TAOS's own global MIN_VOL default


def _load_all_prices() -> pd.DataFrame:
    """No calendar cutoff -- see module docstring: trading gaps can push
    the needed trailing rows arbitrarily far back in calendar time."""
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                """
                SELECT symbol, date, close, volume
                FROM india.prices
                ORDER BY symbol, date
                """
            ),
            con,
        )
    excluded = get_etf_excluded_symbols()
    return df[~df["symbol"].isin(excluded)].reset_index(drop=True)


def compute_daily_breakout_alerts(min_vol: float = MIN_VOL) -> list[dict]:
    """Same per-symbol logic as scan_daily_breakout(), operating on the
    already-loaded recent-prices frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").tail(25).reset_index(drop=True)
        if len(g) < 21:
            continue
        if g["volume"].tail(20).mean() < min_vol:
            continue
        last = g.iloc[-1]
        h20 = g["close"].iloc[-21:-1].max()
        vol20 = g["volume"].iloc[-21:-1].mean()
        if last["close"] <= h20:
            continue
        if last["volume"] <= vol20:
            continue
        as_of = last["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(last["close"]), 2),
                "high_20d": round(float(h20), 2),
                "vol_x_avg": round(float(last["volume"] / vol20), 2),
            }
        )
    return out


def upsert_daily_breakout_alert(alert: dict) -> None:
    """Upserts on (symbol, as_of_date) -- same convention as
    upsert_inside_bar_alert()."""
    stmt = pg_insert(DailyBreakoutAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=DAILY_BREAKOUT_ENGINE_VERSION,
        close=alert["close"],
        high_20d=alert["high_20d"],
        vol_x_avg=alert["vol_x_avg"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "high_20d": stmt.excluded.high_20d,
            "vol_x_avg": stmt.excluded.vol_x_avg,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_daily_breakout_scan() -> dict:
    """Orchestrator: compute today's daily-breakout hits across the whole
    (ETF-excluded) universe in one bulk pass, upsert each. Same
    resilience convention as run_inside_bar_scan() -- a failure on one
    row is caught and logged, not allowed to abort the batch."""
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_daily_breakout_alerts()

    for alert in alerts:
        try:
            upsert_daily_breakout_alert(alert)
            ok += 1
        except Exception:
            logger.exception("daily breakout upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("daily breakout scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's Daily Breakout tile
# ---------------------------------------------------------------------------

def get_daily_breakout_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.daily_breakout_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, high_20d, vol_x_avg
                FROM india.daily_breakout_alerts
                WHERE as_of_date = :d
                ORDER BY vol_x_avg DESC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
