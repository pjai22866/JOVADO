"""Inside Bar scan — a direct port of TAOS's my_scanners.py::scan_inside_bar
(SCANNER_REGISTRY["Inside Bar"]). Decision logic (price floor, volume
floor, strict high/low containment) is unchanged from the original;
only the database mechanics differ (SQLite -> Postgres) plus one
substitution: universe ETF-exclusion now uses Quantora's own
get_etf_excluded_symbols() (hardened 2026-08-27) instead of TAOS's
separate, less rigorous _is_etf() blocklist -- confirmed with Jaimin as
a universe/database-mechanics change, not a change to Inside Bar's own
logic.

Original conditions, preserved exactly:
  - last 2 rows per symbol (today vs. the prior trading day)
  - close >= 100 (today)
  - volume >= min_vol (today), default 100,000
  - today.high < prev.high AND today.low > prev.low (strict, not <=/>=)
No output sort (TAOS's own scan_inside_bar doesn't sort either).

Loads full history, not a bounded calendar window (changed 2026-09-01).
The original 15-day bounded window assumed "prev" (the 2nd-to-last row)
always falls within 15 calendar days of today, which holds for normally-
traded stocks but not for one resuming after a multi-month trading halt
-- e.g. KOPRAN/STLNETWORK/LOKESHMACH each traded once after a 3-4 month
gap, and daily_breakout.py / shoot_demand.py were confirmed (via live
re-verification) to silently drop such fresh symbols under their own
bounded windows. Inside Bar's live audit found no currently-affected
symbol (its 2-row need is small enough that most gaps don't reach it),
but the same failure mode is possible in principle, so this is hardened
the same way as those two and consolidation_21d.py / big_movers.py.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.inside_bar_alert import InsideBarAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

INSIDE_BAR_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_VOL = 100_000  # matches scan_inside_bar's own default
CLOSE_FLOOR = 100  # matches scan_inside_bar's own hardcoded floor


def _load_all_prices() -> pd.DataFrame:
    """No calendar cutoff -- see module docstring: trading gaps can push
    the needed trailing rows arbitrarily far back in calendar time."""
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                """
                SELECT symbol, date, high, low, close, volume
                FROM india.prices
                ORDER BY symbol, date
                """
            ),
            con,
        )
    excluded = get_etf_excluded_symbols()
    return df[~df["symbol"].isin(excluded)].reset_index(drop=True)


def compute_inside_bar_alerts(min_vol: float = MIN_VOL) -> list[dict]:
    """Same per-symbol logic as scan_inside_bar(), operating on the
    already-loaded recent-prices frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").tail(5).reset_index(drop=True)
        if len(g) < 2:
            continue
        last = g.iloc[-1]
        prev = g.iloc[-2]
        if last["close"] < CLOSE_FLOOR:
            continue
        if last["volume"] < min_vol:
            continue
        if last["high"] < prev["high"] and last["low"] > prev["low"]:
            as_of = last["date"]
            out.append(
                {
                    "symbol": sym,
                    "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                    "close": round(float(last["close"]), 2),
                    "today_range": round(float(last["high"] - last["low"]), 2),
                    "prev_range": round(float(prev["high"] - prev["low"]), 2),
                    "volume": int(last["volume"]),
                }
            )
    return out


def upsert_inside_bar_alert(alert: dict) -> None:
    """Upserts on (symbol, as_of_date) -- same convention as
    upsert_pattern_alert() / upsert_staircase_alert()."""
    stmt = pg_insert(InsideBarAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=INSIDE_BAR_ENGINE_VERSION,
        close=alert["close"],
        today_range=alert["today_range"],
        prev_range=alert["prev_range"],
        volume=alert["volume"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "today_range": stmt.excluded.today_range,
            "prev_range": stmt.excluded.prev_range,
            "volume": stmt.excluded.volume,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_inside_bar_scan() -> dict:
    """Orchestrator: compute today's inside-bar hits across the whole
    (ETF-excluded) universe in one bulk pass, upsert each. Same
    resilience convention as the other daily batch jobs -- a failure on
    one row is caught and logged, not allowed to abort the batch."""
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_inside_bar_alerts()

    for alert in alerts:
        try:
            upsert_inside_bar_alert(alert)
            ok += 1
        except Exception:
            logger.exception("inside bar upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("inside bar scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's Inside Bar tile
# ---------------------------------------------------------------------------

def get_inside_bar_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.inside_bar_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, today_range, prev_range, volume
                FROM india.inside_bar_alerts
                WHERE as_of_date = :d
                ORDER BY symbol
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
