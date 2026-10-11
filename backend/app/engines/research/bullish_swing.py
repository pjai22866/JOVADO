"""Bullish Swing Trading scan -- a direct port of TAOS's my_scanners.py::
scan_bullish_swing (SCANNER_REGISTRY["Bullish Swing Trading"]). TAOS's
own docstring: this replicates the parts of the Chartink formula that
are replicable from OHLCV alone -- within 80% of the 250-day high,
EMA10>EMA20>EMA50, no 3%+ daily move in the last 5 days, loose
EMA(volume,20) floor, price floor. TAOS's own docstring notes the
original formula's market-cap (>200cr) and F&O-group filters aren't
replicable here (no such data), so more small-caps appear than the
real Chartink screen would show -- that gap is TAOS's own documented
limitation, not something to fix or redesign here.

Decision logic is otherwise unchanged from the original; only the
database mechanics differ (SQLite -> Postgres) plus the same universe
substitution the other ports made. Full-history load per the standing
policy (EMA10/20/50 and EMA(volume,20) are full-history recursions,
same reasoning as twenty_ema.py).

Original conditions, preserved exactly:
  - full history per symbol, need >= 251 rows so the prior completed
    250-session high excludes today's candle
  - today.close > 20 (price floor)
  - vema20 = EWM(span=20, adjust=False) of volume; today's value must
    be non-NaN and > 50,000
  - h250 = max(high, the 250 completed rows before today)
  - today.close >= 0.80 * h250
  - e10/e20/e50 = EWM(span=10/20/50, adjust=False) of close, today's
    values, all non-NaN
  - e10 > e20 > e50
  - last 5 daily close-to-close % changes (today back to 5 days ago):
    none may be >= +3%; negative pullbacks are allowed by Chartink
Output rows carry pct_of_250d_high (= close/h250*100), ema10, ema50;
sorted by pct_of_250d_high descending, same as TAOS's own
scan_bullish_swing.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.bullish_swing_alert import BullishSwingAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

BULLISH_SWING_ENGINE_VERSION = "1.1.0-chartink-ohclv-rule"

# Note: TAOS's own scan_bullish_swing(min_vol=MIN_VOL) accepts a min_vol
# parameter but never references it in the function body -- a dead
# parameter in the original. Not ported since it has no effect on TAOS's
# own output; adding an unused constant here would misrepresent it as
# functional.


def _load_all_prices() -> pd.DataFrame:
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


def compute_bullish_swing_alerts() -> list[dict]:
    """Same per-symbol logic as scan_bullish_swing(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 251:
            continue
        c, v = g["close"], g["volume"]
        last_close = float(c.iloc[-1])
        if not (last_close > 20):
            continue
        vema20 = v.ewm(span=20, adjust=False).mean()
        if pd.isna(vema20.iloc[-1]) or not (vema20.iloc[-1] > 50000):
            continue
        h250 = g["high"].iloc[-251:-1].max()
        if not (last_close >= 0.80 * h250):
            continue
        e10 = c.ewm(span=10, adjust=False).mean().iloc[-1]
        e20 = c.ewm(span=20, adjust=False).mean().iloc[-1]
        e50 = c.ewm(span=50, adjust=False).mean().iloc[-1]
        if any(pd.isna(x) for x in [e10, e20, e50]):
            continue
        if not (e10 > e20 > e50):
            continue
        recent = c.tail(6)
        # Chartink's condition is `change >= 3`, not `abs(change) >= 3`.
        # A sharp pullback in an otherwise valid trend is therefore allowed.
        daily_chg = (recent.pct_change() * 100).iloc[1:]
        if (daily_chg >= 3).any():
            continue
        as_of = g.iloc[-1]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(last_close, 2),
                "pct_of_250d_high": round(last_close / h250 * 100, 1),
                "ema10": round(float(e10), 2),
                "ema50": round(float(e50), 2),
            }
        )
    return out


def upsert_bullish_swing_alert(alert: dict) -> None:
    stmt = pg_insert(BullishSwingAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=BULLISH_SWING_ENGINE_VERSION,
        close=alert["close"],
        pct_of_250d_high=alert["pct_of_250d_high"],
        ema10=alert["ema10"],
        ema50=alert["ema50"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "pct_of_250d_high": stmt.excluded.pct_of_250d_high,
            "ema10": stmt.excluded.ema10,
            "ema50": stmt.excluded.ema50,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_bullish_swing_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_bullish_swing_alerts()

    for alert in alerts:
        try:
            upsert_bullish_swing_alert(alert)
            ok += 1
        except Exception:
            logger.exception("bullish swing upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("bullish swing scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's Bullish Swing tile
# ---------------------------------------------------------------------------

def get_bullish_swing_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.bullish_swing_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, pct_of_250d_high, ema10, ema50
                FROM india.bullish_swing_alerts
                WHERE as_of_date = :d
                ORDER BY pct_of_250d_high DESC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
