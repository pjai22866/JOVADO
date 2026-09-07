"""VCP (Daily) scan -- a direct port of TAOS's my_scanners.py::
scan_vcp_daily (SCANNER_REGISTRY["VCP (Daily)"]). Same rule set as
scan_vcp() (VCP Weekly) but evaluated directly on daily bars instead of
a weekly resample -- a shorter-term version of the same pattern.
Decision logic (daily uptrend stack EMA13>EMA26>SMA50, rising SMA40,
close>SMA50, plus a 4-day volatility contraction) is unchanged from the
original; only the database mechanics differ (SQLite -> Postgres) plus
the same universe substitution the other ports made.

Loads full daily history per symbol -- EMA13/26 are recursive over the
whole series (same reasoning as twenty_ema.py) and per the standing
full-history policy (calendar-bounded windows are unsafe for symbols
with trading gaps, confirmed via real bugs in several earlier ports).

Original conditions, preserved exactly:
  - daily history per symbol, need >= 60 rows
  - mean volume of the trailing 20 rows (including today) >= min_vol,
    default 1,000,000 (TAOS's own global MIN_VOL)
  - today.close >= 10 (price floor)
  - ema13 = EWM(span=13, adjust=False) of daily close
  - ema26 = EWM(span=26, adjust=False) of daily close
  - sma40 = rolling(40).mean() of daily close
  - sma50 = rolling(50).mean() of daily close
  - today's ema13/ema26/sma40/sma50 all non-NaN
  - today.ema13 > today.ema26 > today.sma50
  - sma40[-1] > sma40[-5] (rising, 4 trading days back)
  - today.close > today.sma50
  - daily ranges = (high - low) for the last 4 days;
    ranges[-1] < ranges[-2] < ranges[-3] (shrinking)
Output rows carry ema13, sma50, last_range (= ranges[-1]); sorted by
last_range ascending, same as TAOS's own scan_vcp_daily.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.vcp_daily_alert import VcpDailyAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

VCP_DAILY_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_VOL = 1_000_000  # matches TAOS's own global MIN_VOL default


def _load_all_prices() -> pd.DataFrame:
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


def compute_vcp_daily_alerts(min_vol: float = MIN_VOL) -> list[dict]:
    """Same per-symbol logic as scan_vcp_daily(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 60:
            continue
        if g["volume"].tail(20).mean() < min_vol:
            continue
        if g.iloc[-1]["close"] < 10:
            continue
        d = g.copy()
        d["ema13"] = d["close"].ewm(span=13, adjust=False).mean()
        d["ema26"] = d["close"].ewm(span=26, adjust=False).mean()
        d["sma40"] = d["close"].rolling(40).mean()
        d["sma50"] = d["close"].rolling(50).mean()
        last = d.iloc[-1]
        if any(pd.isna(x) for x in [last["ema13"], last["ema26"], last["sma40"], last["sma50"]]):
            continue
        if not (last["ema13"] > last["ema26"] > last["sma50"]):
            continue
        if d["sma40"].iloc[-1] <= d["sma40"].iloc[-5]:
            continue
        if last["close"] <= last["sma50"]:
            continue
        ranges = (d["high"].tail(4) - d["low"].tail(4)).values
        if not (ranges[-1] < ranges[-2] < ranges[-3]):
            continue
        as_of = last["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(last["close"]), 2),
                "ema13": round(float(last["ema13"]), 2),
                "sma50": round(float(last["sma50"]), 2),
                "last_range": round(float(ranges[-1]), 2),
            }
        )
    return out


def upsert_vcp_daily_alert(alert: dict) -> None:
    stmt = pg_insert(VcpDailyAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=VCP_DAILY_ENGINE_VERSION,
        close=alert["close"],
        ema13=alert["ema13"],
        sma50=alert["sma50"],
        last_range=alert["last_range"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "ema13": stmt.excluded.ema13,
            "sma50": stmt.excluded.sma50,
            "last_range": stmt.excluded.last_range,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_vcp_daily_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_vcp_daily_alerts()

    for alert in alerts:
        try:
            upsert_vcp_daily_alert(alert)
            ok += 1
        except Exception:
            logger.exception("vcp daily upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("vcp daily scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's VCP (Daily) tile
# ---------------------------------------------------------------------------

def get_vcp_daily_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.vcp_daily_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, ema13, sma50, last_range
                FROM india.vcp_daily_alerts
                WHERE as_of_date = :d
                ORDER BY last_range ASC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
