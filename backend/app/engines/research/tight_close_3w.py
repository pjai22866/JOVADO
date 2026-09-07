"""3-Week Tight Close scan -- a direct port of TAOS's my_scanners.py::
scan_3w_tight_close (SCANNER_REGISTRY["3-Week Tight Close"]). Decision
logic (last 3 weekly closes within 3.01% of each other, up 30%+ from
the close exactly 63 trading days ago, price floor > 30, loose 50-day
volume SMA floor) is unchanged from the original; only the database
mechanics differ (SQLite -> Postgres) plus the same universe
substitution the other ports made. Full-history load per the standing
policy -- both for the weekly resample (needs full daily OHLCV) and
because the 63-rows-back single-day lookup and 50-day volume SMA are
both exposed to the same trading-gap risk already confirmed real in
several earlier ports.

Weekly resampling replicates TAOS's own to_weekly(): W-FRI (week ends
Friday), open=first/high=max/low=min/close=last/volume=sum, dropna.

Original conditions, preserved exactly:
  - full daily history per symbol, need >= 70 rows
  - today.close > 30 (price floor)
  - vsma50 = rolling(50).mean() of daily volume; today's value must be
    non-NaN and >= 10,000
  - low_63ago = daily low exactly 63 rows before today (a single-day
    lookup, not a rolling min)
  - today.close >= low_63ago * 1.3
  - weekly series w = to_weekly(daily), need >= 4 weekly rows
  - last 3 weekly closes: range_pct = abs(max/min - 1) * 100 <= 3.01
    (skipped if the 3-week min close <= 0)
Output rows carry close_range_3w_pct, vs_63d_low_pct (= close/low_63ago
- 1, as a percent); sorted by close_range_3w_pct ascending, same as
TAOS's own scan_3w_tight_close.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.tight_close_3w_alert import TightClose3wAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

TIGHT_CLOSE_3W_ENGINE_VERSION = "1.0.0-quantora-1"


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


def compute_tight_close_3w_alerts() -> list[dict]:
    """Same per-symbol logic as scan_3w_tight_close(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 70:
            continue
        c, v = g["close"], g["volume"]
        last_close = float(c.iloc[-1])
        if not (last_close > 30):
            continue
        vsma50 = v.rolling(50).mean()
        if pd.isna(vsma50.iloc[-1]) or not (vsma50.iloc[-1] >= 10000):
            continue
        low_63ago = float(g["low"].iloc[-64])
        if not (last_close >= low_63ago * 1.3):
            continue
        w = _to_weekly(g)
        if len(w) < 4:
            continue
        wc3 = w["close"].tail(3)
        wmax = float(wc3.max())
        wmin = float(wc3.min())
        if wmin <= 0:
            continue
        rng_pct = abs((wmax / wmin - 1) * 100)
        if not (rng_pct <= 3.01):
            continue
        as_of = g.iloc[-1]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(last_close, 2),
                "close_range_3w_pct": round(rng_pct, 2),
                "vs_63d_low_pct": round((last_close / low_63ago - 1) * 100, 2),
            }
        )
    return out


def upsert_tight_close_3w_alert(alert: dict) -> None:
    stmt = pg_insert(TightClose3wAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=TIGHT_CLOSE_3W_ENGINE_VERSION,
        close=alert["close"],
        close_range_3w_pct=alert["close_range_3w_pct"],
        vs_63d_low_pct=alert["vs_63d_low_pct"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "close_range_3w_pct": stmt.excluded.close_range_3w_pct,
            "vs_63d_low_pct": stmt.excluded.vs_63d_low_pct,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_tight_close_3w_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_tight_close_3w_alerts()

    for alert in alerts:
        try:
            upsert_tight_close_3w_alert(alert)
            ok += 1
        except Exception:
            logger.exception("3w tight close upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("3w tight close scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's 3-Week Tight Close tile
# ---------------------------------------------------------------------------

def get_tight_close_3w_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.tight_close_3w_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, close_range_3w_pct, vs_63d_low_pct
                FROM india.tight_close_3w_alerts
                WHERE as_of_date = :d
                ORDER BY close_range_3w_pct ASC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
