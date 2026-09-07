"""Cup Pattern (52w High) scan -- a direct port of TAOS's
my_scanners.py::scan_cup_pattern (SCANNER_REGISTRY["Cup Pattern (52w
High)"]). Decision logic (close within 2% of 52-week high, above-
average volume, liquidity + price floor) is unchanged from the
original; only the database mechanics differ (SQLite -> Postgres) plus
the same universe substitution the other ports made.

h52w = max(high) over the trailing 252 rows if the symbol has >= 252
rows, else max(high) over its ENTIRE history. That "else" branch means
a bounded calendar-day cutoff could silently truncate a short-history
symbol's true history (e.g. sporadic trading with gaps spanning years
but < 252 total rows) and produce a wrong 52w high -- same reasoning
as twenty_ema.py and ipo.py. So this port loads each qualifying
symbol's full price history, same as TAOS's own load_prices().

Original conditions, preserved exactly:
  - full history per symbol, need >= 60 rows
  - mean volume of the trailing 20 rows (including today) >= min_vol,
    default 1,000,000 (TAOS's own global MIN_VOL)
  - today.close >= 20 (price floor)
  - h52w = max(high, last 252 rows) if len >= 252 else max(high, all rows)
  - dist = (h52w - today.close) / h52w * 100 <= 2
  - vol20 = mean volume of the 20 rows BEFORE today (excludes today)
  - today.volume > vol20 (strict)
Output rows carry high_52w, below_high_pct, vol_x_avg; sorted by
below_high_pct ascending, same as TAOS's own scan_cup_pattern.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.cup_pattern_alert import CupPatternAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

CUP_PATTERN_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_VOL = 1_000_000  # matches TAOS's own global MIN_VOL default


def _load_all_prices() -> pd.DataFrame:
    """No calendar cutoff -- see module docstring: h52w's short-history
    fallback needs each symbol's full history to match TAOS's own
    unbounded computation."""
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                """
                SELECT symbol, date, high, close, volume
                FROM india.prices
                ORDER BY symbol, date
                """
            ),
            con,
        )
    excluded = get_etf_excluded_symbols()
    return df[~df["symbol"].isin(excluded)].reset_index(drop=True)


def compute_cup_pattern_alerts(min_vol: float = MIN_VOL) -> list[dict]:
    """Same per-symbol logic as scan_cup_pattern(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 60:
            continue
        if g["volume"].tail(20).mean() < min_vol:
            continue
        last = g.iloc[-1]
        if last["close"] < 20:
            continue
        h52w = g["high"].tail(252).max() if len(g) >= 252 else g["high"].max()
        dist = (h52w - last["close"]) / h52w * 100
        if dist > 2:
            continue
        vol20 = g["volume"].iloc[-21:-1].mean()
        if last["volume"] <= vol20:
            continue
        as_of = last["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(last["close"]), 2),
                "high_52w": round(float(h52w), 2),
                "below_high_pct": round(float(dist), 2),
                "vol_x_avg": round(float(last["volume"] / vol20), 2),
            }
        )
    return out


def upsert_cup_pattern_alert(alert: dict) -> None:
    stmt = pg_insert(CupPatternAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=CUP_PATTERN_ENGINE_VERSION,
        close=alert["close"],
        high_52w=alert["high_52w"],
        below_high_pct=alert["below_high_pct"],
        vol_x_avg=alert["vol_x_avg"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "high_52w": stmt.excluded.high_52w,
            "below_high_pct": stmt.excluded.below_high_pct,
            "vol_x_avg": stmt.excluded.vol_x_avg,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_cup_pattern_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_cup_pattern_alerts()

    for alert in alerts:
        try:
            upsert_cup_pattern_alert(alert)
            ok += 1
        except Exception:
            logger.exception("cup pattern upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("cup pattern scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's Cup Pattern tile
# ---------------------------------------------------------------------------

def get_cup_pattern_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.cup_pattern_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, high_52w, below_high_pct, vol_x_avg
                FROM india.cup_pattern_alerts
                WHERE as_of_date = :d
                ORDER BY below_high_pct ASC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
