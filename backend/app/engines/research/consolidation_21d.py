"""21D Consolidation BO scan -- a direct port of TAOS's my_scanners.py::
scan_21d_consolidation (SCANNER_REGISTRY["21D Consolidation BO"]).

scan_21d_consolidation() has two modes, mode="breakout" (default) and
mode="approaching". SCANNER_REGISTRY references the bare function with
no bound args, so the registry always calls it with the default
mode="breakout" -- the "approaching" branch (evening watchlist, its own
tightness/approach_pct presets) is a separate feature not exposed
through the registry's call signature, so it is intentionally NOT
ported here; only the breakout branch is.

Decision logic (fresh break above the trailing 21-day close-high on a
volume surge, prior 30-day range capped at 30%) is unchanged from the
original; only the database mechanics differ (SQLite -> Postgres) plus
the same universe substitution the other ports made.

Loads full history, not a bounded calendar window. Verification against
TAOS's live output caught STLNETWORK: a 3-month trading gap (halt/
suspension, 2026-05-18 -> 2026-08-11) pushed its "21 rows before today"
back to mid-May, outside a 60-calendar-day cutoff that comfortably
covers 30 *trading* days under normal conditions. The earlier "small
bounded window = safe" heuristic (from daily_breakout.py, shoot_demand.py)
was wrong in general: NSE trading gaps can be arbitrarily large, so any
fixed calendar cutoff can silently truncate a symbol's needed trailing
rows regardless of how few rows are nominally needed -- same root cause
as the big_movers.py fix, just triggered by fewer rows.

Original conditions, preserved exactly:
  - trailing window per symbol, need >= 25 rows
  - mean volume of the trailing 20 rows (including today) >= min_vol,
    default 1,000,000 (TAOS's own global MIN_VOL)
  - today.close >= 10 (price floor)
  - h21 = max(close, the 21 rows BEFORE today, excludes today)
  - l21 = min(close, same 21-row range)
  - vol_sma20 = mean(volume, the 20 rows BEFORE today, excludes today)
  - consol_range = (h21 - l21) / h21; skip if > 0.30
  - today.close > h21 (fresh break above)
  - yesterday.close < h21 (wasn't already above -- genuinely fresh)
  - today.volume >= 1.5 * vol_sma20 (volume surge)
Output rows carry high_21d, vol_x_avg, range_pct; sorted by vol_x_avg
descending, same as TAOS's own scan_21d_consolidation (breakout mode).
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.consolidation_21d_alert import Consolidation21dAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

CONSOLIDATION_21D_ENGINE_VERSION = "1.0.0-quantora-1"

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


def compute_consolidation_21d_alerts(min_vol: float = MIN_VOL) -> list[dict]:
    """Same per-symbol logic as scan_21d_consolidation(mode="breakout"),
    operating on the already-loaded recent-prices frame instead of
    re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").tail(30).reset_index(drop=True)
        if len(g) < 25:
            continue
        if g["volume"].tail(20).mean() < min_vol:
            continue
        last = g.iloc[-1]
        if last["close"] < 10:
            continue
        h21 = g["close"].iloc[-22:-1].max()
        l21 = g["close"].iloc[-22:-1].min()
        prev = g.iloc[-2]
        vol_sma20 = g["volume"].iloc[-21:-1].mean()
        consol_range = (h21 - l21) / h21
        if consol_range > 0.30:
            continue
        if last["close"] <= h21:
            continue
        if prev["close"] >= h21:
            continue
        if last["volume"] < 1.5 * vol_sma20:
            continue
        as_of = last["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(last["close"]), 2),
                "high_21d": round(float(h21), 2),
                "vol_x_avg": round(float(last["volume"] / vol_sma20), 2),
                "range_pct": round(float(consol_range * 100), 2),
            }
        )
    return out


def upsert_consolidation_21d_alert(alert: dict) -> None:
    stmt = pg_insert(Consolidation21dAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=CONSOLIDATION_21D_ENGINE_VERSION,
        close=alert["close"],
        high_21d=alert["high_21d"],
        vol_x_avg=alert["vol_x_avg"],
        range_pct=alert["range_pct"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "high_21d": stmt.excluded.high_21d,
            "vol_x_avg": stmt.excluded.vol_x_avg,
            "range_pct": stmt.excluded.range_pct,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_consolidation_21d_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_consolidation_21d_alerts()

    for alert in alerts:
        try:
            upsert_consolidation_21d_alert(alert)
            ok += 1
        except Exception:
            logger.exception("21d consolidation upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("21d consolidation scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's 21-Day Consolidation tile
# ---------------------------------------------------------------------------

def get_consolidation_21d_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.consolidation_21d_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, high_21d, vol_x_avg, range_pct
                FROM india.consolidation_21d_alerts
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
