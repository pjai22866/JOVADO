"""20 EMA scan -- a direct port of TAOS's my_scanners.py::scan_20ema
(SCANNER_REGISTRY["20 EMA"]). Decision logic (close above its own 20 EMA,
day-over-day change bounded to +/-4.5%, liquidity floor) is unchanged
from the original; only the database mechanics differ (SQLite ->
Postgres) plus the same universe substitution Inside Bar and Daily
Breakout made: get_etf_excluded_symbols() instead of TAOS's own
_is_etf() blocklist -- a universe/database-mechanics change, not a
change to 20 EMA's own logic.

Unlike Inside Bar (2-row lookback) and Daily Breakout (fixed 21-row
window), scan_20ema's ema20 = close.ewm(span=20, adjust=False).mean()
is a recursive computation seeded at each symbol's FIRST row in TAOS's
own unbounded load_prices() -- there is no bounded window to port
mechanically. A calendar-day cutoff here would be a logic change (a
different, truncated seed shifts the recursive average), not just
query scoping. So this port loads each qualifying symbol's full price
history, same as TAOS's own load_prices() does against SQLite.

Original conditions, preserved exactly:
  - full history per symbol, need >= 25 rows
  - mean volume of the trailing 20 rows (including today) >= min_vol,
    default 1,000,000 (TAOS's own global MIN_VOL)
  - ema20 = EWM(span=20, adjust=False) of close, over full history
  - today.close > today.ema20 (strict)
  - chg = (today.close - prev.close) / prev.close * 100
  - -4.5 <= chg <= 4.5 (inclusive both ends)
Output rows carry chg_pct and today's raw volume; sorted by chg_pct
descending, same as TAOS's own scan_20ema.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.ema20_alert import Ema20Alert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

EMA20_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_VOL = 1_000_000  # matches TAOS's own global MIN_VOL default


def _load_all_prices() -> pd.DataFrame:
    """No calendar cutoff -- see module docstring: ema20 needs each
    symbol's full history to match TAOS's own unbounded computation."""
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


def compute_ema20_alerts(min_vol: float = MIN_VOL) -> list[dict]:
    """Same per-symbol logic as scan_20ema(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 25:
            continue
        if g["volume"].tail(20).mean() < min_vol:
            continue
        g["ema20"] = g["close"].ewm(span=20, adjust=False).mean()
        last = g.iloc[-1]
        prev = g.iloc[-2]
        if last["close"] <= last["ema20"]:
            continue
        chg = (last["close"] - prev["close"]) / prev["close"] * 100
        if not (-4.5 <= chg <= 4.5):
            continue
        as_of = last["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(last["close"]), 2),
                "ema20": round(float(last["ema20"]), 2),
                "chg_pct": round(float(chg), 2),
                "volume": int(last["volume"]),
            }
        )
    return out


def upsert_ema20_alert(alert: dict) -> None:
    """Upserts on (symbol, as_of_date) -- same convention as
    upsert_daily_breakout_alert()."""
    stmt = pg_insert(Ema20Alert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=EMA20_ENGINE_VERSION,
        close=alert["close"],
        ema20=alert["ema20"],
        chg_pct=alert["chg_pct"],
        volume=alert["volume"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "ema20": stmt.excluded.ema20,
            "chg_pct": stmt.excluded.chg_pct,
            "volume": stmt.excluded.volume,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_ema20_scan() -> dict:
    """Orchestrator: compute today's 20 EMA hits across the whole
    (ETF-excluded) universe in one bulk pass, upsert each. Same
    resilience convention as run_daily_breakout_scan() -- a failure on
    one row is caught and logged, not allowed to abort the batch."""
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_ema20_alerts()

    for alert in alerts:
        try:
            upsert_ema20_alert(alert)
            ok += 1
        except Exception:
            logger.exception("20 ema upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("20 ema scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's 20 EMA tile
# ---------------------------------------------------------------------------

def get_ema20_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.ema20_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, ema20, chg_pct, volume
                FROM india.ema20_alerts
                WHERE as_of_date = :d
                ORDER BY chg_pct DESC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
