"""Shoot From Demand Zone scan -- a direct port of TAOS's
my_scanners.py::scan_shoot_demand (SCANNER_REGISTRY["Shoot From Demand
Zone"]). Decision logic (today up >= 5%, prior two days each quiet
<= 5% close-to-close, price floor > 40, no volume filter) is unchanged
from the original; only the database mechanics differ (SQLite ->
Postgres) plus the same universe substitution the other ports made.

Original conditions, preserved exactly:
  - last 4 rows per symbol (today, yesterday, 2d ago, 3d ago)
  - today.close > 40 (price floor)
  - none of yesterday/2d-ago/3d-ago closes may be zero
  - today_chg = (today.close - yesterday.close) / yesterday.close * 100 >= 5
  - abs(yesterday.close - 2d_ago.close) / 2d_ago.close * 100 <= 5
  - abs(2d_ago.close - 3d_ago.close) / 3d_ago.close * 100 <= 5
Output rows carry today_gain_pct, prev_chg_pct, prev2_chg_pct; sorted
by today_gain_pct descending, same as TAOS's own scan_shoot_demand.

Loads full history, not a bounded calendar window (changed 2026-09-01).
The original 15-day bounded window assumed the 3 prior rows always
fall within 15 calendar days of today, which fails for a stock
resuming after a multi-month trading halt -- live re-verification
found CORDSCABLE, LOKESHMACH, and MODISONLTD (each freshly synced,
each resuming after a 3+ month gap) silently dropped by the bounded
window despite qualifying under TAOS's own full-history scan. Same
root cause as big_movers.py / consolidation_21d.py / inside_bar.py /
daily_breakout.py's fixes.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.shoot_demand_alert import ShootDemandAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

SHOOT_DEMAND_ENGINE_VERSION = "1.0.0-quantora-1"

def _load_all_prices() -> pd.DataFrame:
    """No calendar cutoff -- see module docstring: trading gaps can push
    the needed trailing rows arbitrarily far back in calendar time."""
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                """
                SELECT symbol, date, close
                FROM india.prices
                ORDER BY symbol, date
                """
            ),
            con,
        )
    excluded = get_etf_excluded_symbols()
    return df[~df["symbol"].isin(excluded)].reset_index(drop=True)


def compute_shoot_demand_alerts() -> list[dict]:
    """Same per-symbol logic as scan_shoot_demand(), operating on the
    already-loaded recent-prices frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").tail(6).reset_index(drop=True)
        if len(g) < 4:
            continue
        c = g["close"]
        last_close = float(c.iloc[-1])
        if not (last_close > 40):
            continue
        c1 = float(c.iloc[-2])
        c2 = float(c.iloc[-3])
        c3 = float(c.iloc[-4])
        if c1 == 0 or c2 == 0 or c3 == 0:
            continue
        today_chg = (last_close - c1) / c1 * 100
        if not (today_chg >= 5):
            continue
        prev_chg = abs(c1 - c2) / c2 * 100
        if not (prev_chg <= 5):
            continue
        prev2_chg = abs(c2 - c3) / c3 * 100
        if not (prev2_chg <= 5):
            continue
        as_of = g.iloc[-1]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(last_close, 2),
                "today_gain_pct": round(float(today_chg), 2),
                "prev_chg_pct": round(float(prev_chg), 2),
                "prev2_chg_pct": round(float(prev2_chg), 2),
            }
        )
    return out


def upsert_shoot_demand_alert(alert: dict) -> None:
    stmt = pg_insert(ShootDemandAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=SHOOT_DEMAND_ENGINE_VERSION,
        close=alert["close"],
        today_gain_pct=alert["today_gain_pct"],
        prev_chg_pct=alert["prev_chg_pct"],
        prev2_chg_pct=alert["prev2_chg_pct"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "today_gain_pct": stmt.excluded.today_gain_pct,
            "prev_chg_pct": stmt.excluded.prev_chg_pct,
            "prev2_chg_pct": stmt.excluded.prev2_chg_pct,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_shoot_demand_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_shoot_demand_alerts()

    for alert in alerts:
        try:
            upsert_shoot_demand_alert(alert)
            ok += 1
        except Exception:
            logger.exception("shoot demand upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("shoot demand scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's Shoot Demand tile
# ---------------------------------------------------------------------------

def get_shoot_demand_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.shoot_demand_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, today_gain_pct, prev_chg_pct, prev2_chg_pct
                FROM india.shoot_demand_alerts
                WHERE as_of_date = :d
                ORDER BY today_gain_pct DESC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
