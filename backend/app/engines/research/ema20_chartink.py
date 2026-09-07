"""20 EMA Pullback (Chartink) scan -- a direct port of TAOS's
my_scanners.py::scan_20ema_chartink (SCANNER_REGISTRY["20 EMA Pullback
(Chartink)"]). TAOS's own docstring: this is a proxy for the original
Chartink formula's buyer/seller-initiated-trades order-flow filter
(tick data the DB lacks) -- TAOS substitutes a turnover floor + a
delivery-% floor as an "active real participation" proxy. That proxy
choice is TAOS's own design, preserved exactly as-is; nothing about it
is re-derived or redesigned here.

Decision logic (turnover floor, delivery-% floor, price floor, close
above its own 20 EMA, calm day +/-4.5%) is unchanged from the original;
only the database mechanics differ (SQLite -> Postgres) plus the same
universe substitution the other ports made. Full-history load per the
standing policy (ema20 is a full-history EWM recursion, same reasoning
as twenty_ema.py; also calendar-bounded windows are unsafe for symbols
with trading gaps).

Original conditions, preserved exactly:
  - full history per symbol, need >= 55 rows
  - turn = (volume * close).rolling(20).mean(); today's value must be
    non-NaN and >= min_turnover, default 50,000,000
  - dval = today's deliv_pct; must be non-NaN and >= min_deliv, default 40.0
  - today.close > 30 (price floor)
  - ema20 = EWM(span=20, adjust=False) of close, over full history
  - today.close > today.ema20 (strict)
  - prev_close must not be 0
  - chg = (today.close - prev_close) / prev_close * 100
  - -4.5 <= chg <= 4.5 (inclusive both ends)
Output rows carry ema20, chg_pct, deliv_pct, turnover_cr; sorted by
turnover_cr descending, same as TAOS's own scan_20ema_chartink.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.ema20_chartink_alert import Ema20ChartinkAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

EMA20_CHARTINK_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_DELIV = 40.0  # matches scan_20ema_chartink's own default
MIN_TURNOVER = 50_000_000  # matches scan_20ema_chartink's own default


def _load_all_prices() -> pd.DataFrame:
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                """
                SELECT symbol, date, close, volume, deliv_pct
                FROM india.prices
                ORDER BY symbol, date
                """
            ),
            con,
        )
    excluded = get_etf_excluded_symbols()
    return df[~df["symbol"].isin(excluded)].reset_index(drop=True)


def compute_ema20_chartink_alerts(
    min_deliv: float = MIN_DELIV, min_turnover: float = MIN_TURNOVER
) -> list[dict]:
    """Same per-symbol logic as scan_20ema_chartink(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 55:
            continue
        c, v = g["close"], g["volume"]
        last_close = float(c.iloc[-1])
        turn = (v * c).rolling(20).mean()
        if pd.isna(turn.iloc[-1]) or turn.iloc[-1] < min_turnover:
            continue
        dval = g["deliv_pct"].iloc[-1]
        if pd.isna(dval) or float(dval) < min_deliv:
            continue
        if not (last_close > 30):
            continue
        ema20 = c.ewm(span=20, adjust=False).mean()
        if not (last_close > ema20.iloc[-1]):
            continue
        prev_close = float(c.iloc[-2])
        if prev_close == 0:
            continue
        chg = (last_close - prev_close) / prev_close * 100
        if not (-4.5 <= chg <= 4.5):
            continue
        as_of = g.iloc[-1]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(last_close, 2),
                "ema20": round(float(ema20.iloc[-1]), 2),
                "chg_pct": round(float(chg), 2),
                "deliv_pct": round(float(dval), 1),
                "turnover_cr": round(float(turn.iloc[-1]) / 1e7, 1),
            }
        )
    return out


def upsert_ema20_chartink_alert(alert: dict) -> None:
    stmt = pg_insert(Ema20ChartinkAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=EMA20_CHARTINK_ENGINE_VERSION,
        close=alert["close"],
        ema20=alert["ema20"],
        chg_pct=alert["chg_pct"],
        deliv_pct=alert["deliv_pct"],
        turnover_cr=alert["turnover_cr"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "ema20": stmt.excluded.ema20,
            "chg_pct": stmt.excluded.chg_pct,
            "deliv_pct": stmt.excluded.deliv_pct,
            "turnover_cr": stmt.excluded.turnover_cr,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_ema20_chartink_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_ema20_chartink_alerts()

    for alert in alerts:
        try:
            upsert_ema20_chartink_alert(alert)
            ok += 1
        except Exception:
            logger.exception("20 ema chartink upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("20 ema chartink scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's 20 EMA (Chartink) tile
# ---------------------------------------------------------------------------

def get_ema20_chartink_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.ema20_chartink_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, ema20, chg_pct, deliv_pct, turnover_cr
                FROM india.ema20_chartink_alerts
                WHERE as_of_date = :d
                ORDER BY turnover_cr DESC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
