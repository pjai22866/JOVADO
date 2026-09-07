"""VCP (Weekly) scan -- a direct port of TAOS's my_scanners.py::scan_vcp
(SCANNER_REGISTRY["VCP (Weekly)"]). Decision logic (weekly uptrend
stack EMA13>EMA26>SMA50, rising SMA40, close>SMA50, plus a 3-week
volatility contraction) is unchanged from the original; only the
database mechanics differ (SQLite -> Postgres) plus the same universe
substitution the other ports made.

Loads full daily history per symbol (open/high/low/close/volume all
needed for weekly OHLCV resampling) -- both because EMA13/26 are
recursive over the whole weekly series (same reasoning as twenty_ema.py)
and per the standing full-history policy (calendar-bounded windows are
unsafe for symbols with trading gaps, confirmed via real bugs in
big_movers.py / consolidation_21d.py / daily_breakout.py / shoot_demand.py).

Weekly resampling replicates TAOS's own to_weekly(): W-FRI (week ends
Friday), open=first/high=max/low=min/close=last/volume=sum, dropna
(weeks with no trading data are dropped, not zero-filled).

Original conditions, preserved exactly:
  - daily history per symbol, need >= 60 daily rows
  - mean daily volume of the trailing 20 rows (including today) >=
    min_vol, default 1,000,000 (TAOS's own global MIN_VOL)
  - today.close >= 10 (daily price floor)
  - weekly series w = to_weekly(daily), need >= 30 weekly rows
  - w.ema13 = EWM(span=13, adjust=False) of weekly close
  - w.ema26 = EWM(span=26, adjust=False) of weekly close
  - w.sma40 = rolling(40).mean() of weekly close
  - w.sma50 = rolling(50).mean() of weekly close
  - last week's ema13/ema26/sma40/sma50 all non-NaN
  - last_week.ema13 > last_week.ema26 > last_week.sma50
  - w.sma40[-1] > w.sma40[-5] (rising, 4 weeks back)
  - last_week.close > last_week.sma50
  - weekly ranges = (high - low) for the last 4 weeks;
    ranges[-1] < ranges[-2] < ranges[-3] (shrinking)
Output rows carry ema13, sma50, last_range (= ranges[-1], the most
recent weekly range); sorted by last_range ascending, same as TAOS's
own scan_vcp. as_of_date uses each symbol's last DAILY row's date
(same convention as every other alert table -- the daily pull date,
not the weekly bar's Friday date).
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.vcp_weekly_alert import VcpWeeklyAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

VCP_WEEKLY_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_VOL = 1_000_000  # matches TAOS's own global MIN_VOL default


def _load_all_prices() -> pd.DataFrame:
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                """
                SELECT symbol, date, open, high, low, close, volume
                FROM india.prices
                ORDER BY symbol, date
                """
            ),
            con,
        )
    excluded = get_etf_excluded_symbols()
    df = df[~df["symbol"].isin(excluded)].reset_index(drop=True)
    df["date"] = pd.to_datetime(df["date"])
    return df


def _to_weekly(g: pd.DataFrame) -> pd.DataFrame:
    """Same as TAOS's own to_weekly(): week ends Friday."""
    g = g.set_index("date").sort_index()
    w = g.resample("W-FRI").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    ).dropna()
    return w.reset_index()


def compute_vcp_weekly_alerts(min_vol: float = MIN_VOL) -> list[dict]:
    """Same per-symbol logic as scan_vcp(), operating on the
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
        w = _to_weekly(g)
        if len(w) < 30:
            continue
        w["ema13"] = w["close"].ewm(span=13, adjust=False).mean()
        w["ema26"] = w["close"].ewm(span=26, adjust=False).mean()
        w["sma40"] = w["close"].rolling(40).mean()
        w["sma50"] = w["close"].rolling(50).mean()
        last_w = w.iloc[-1]
        if any(pd.isna(x) for x in [last_w["ema13"], last_w["ema26"], last_w["sma40"], last_w["sma50"]]):
            continue
        if not (last_w["ema13"] > last_w["ema26"] > last_w["sma50"]):
            continue
        if w["sma40"].iloc[-1] <= w["sma40"].iloc[-5]:
            continue
        if last_w["close"] <= last_w["sma50"]:
            continue
        ranges = (w["high"].tail(4) - w["low"].tail(4)).values
        if not (ranges[-1] < ranges[-2] < ranges[-3]):
            continue
        as_of = g.iloc[-1]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(last_w["close"]), 2),
                "ema13": round(float(last_w["ema13"]), 2),
                "sma50": round(float(last_w["sma50"]), 2),
                "last_range": round(float(ranges[-1]), 2),
            }
        )
    return out


def upsert_vcp_weekly_alert(alert: dict) -> None:
    stmt = pg_insert(VcpWeeklyAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=VCP_WEEKLY_ENGINE_VERSION,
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


def run_vcp_weekly_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_vcp_weekly_alerts()

    for alert in alerts:
        try:
            upsert_vcp_weekly_alert(alert)
            ok += 1
        except Exception:
            logger.exception("vcp weekly upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("vcp weekly scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's VCP tile
# ---------------------------------------------------------------------------

def get_vcp_weekly_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.vcp_weekly_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, ema13, sma50, last_range
                FROM india.vcp_weekly_alerts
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
