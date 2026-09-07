"""Prev 3-Week Tight Base scan -- a direct port of TAOS's
my_scanners.py::scan_3w_tight_base (SCANNER_REGISTRY["Prev 3W Tight
Base"]). Decision logic (3 completed weeks with high/low ratio < 1.15,
weekly volume below its 10-week SMA, a loose relative-strength check
vs. the index, price/volume/change floors) is unchanged from the
original; only the database mechanics differ (SQLite -> Postgres) plus
the same universe substitution the other ports made.

TAOS's own docstring: the relative-strength check uses Chartink's
FROZEN index constants (IDX_NOW/IDX_175/IDX_123), captured at the
scanner's original creation time -- not live index values, not
recomputed here. These are literal constants in TAOS's own read-only
source; ported byte-identical, never updated or re-derived.

Full-history load per the standing policy -- both for the weekly
resample (needs full daily OHLCV) and because the RS check does
single-day lookups up to 176 rows back, exposed to the same
trading-gap risk already confirmed real in several earlier ports.

Original conditions, preserved exactly:
  - full daily history per symbol, need >= 30 rows
  - mean volume of the trailing 20 rows (including today) >= min_vol,
    default 1,000,000 (TAOS's own global MIN_VOL)
  - today.close >= 20 (price floor)
  - today.volume > 0
  - today.close != yesterday.close (change% must not be exactly 0)
  - weekly series w = to_weekly(daily), need >= 14 weekly rows
  - prev3 = the 3 completed weeks ending 1 week ago (w.iloc[-4:-1],
    excludes the current still-forming week)
  - hi3 = max(prev3.high), lo3 = min(prev3.low); skip if lo3 <= 0 or
    hi3/lo3 >= 1.15
  - wvol_sma10 = rolling(10).mean() of weekly volume; skip if the value
    1 week ago is NaN or that week's volume >= its own SMA10
  - RS check: try the 175-trading-day-ago comparison first (only if
    len(close) > 175), else the 123-trading-day-ago comparison (only
    if len(close) > 123); each computes stock_ratio = today.close /
    close[N rows back], passes if (stock_ratio / rs_div - 1) > -0.5
    where rs_div = IDX_NOW / IDX_175 or IDX_NOW / IDX_123; skip if
    neither branch passes
Output rows carry ratio_3w (= hi3/lo3), range_3w_pct (= (hi3-lo3) /
mean(prev3.close) * 100); sorted by range_3w_pct ascending, same as
TAOS's own scan_3w_tight_base.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.tight_base_3w_alert import TightBase3wAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

TIGHT_BASE_3W_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_VOL = 1_000_000  # matches TAOS's own global MIN_VOL default

# Chartink's frozen index constants, copied verbatim from TAOS's own
# scan_3w_tight_base -- not live index values, never updated here.
IDX_NOW = 19465.00
IDX_175 = 18812.50
IDX_123 = 17929.85
RS175_DIV = IDX_NOW / IDX_175
RS123_DIV = IDX_NOW / IDX_123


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


def compute_tight_base_3w_alerts(min_vol: float = MIN_VOL) -> list[dict]:
    """Same per-symbol logic as scan_3w_tight_base(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 30:
            continue
        if min_vol and g["volume"].tail(20).mean() < min_vol:
            continue
        c = g["close"]
        last_close = float(c.iloc[-1])
        if last_close < 20:
            continue
        if float(g["volume"].iloc[-1]) <= 0:
            continue
        if c.iloc[-1] == c.iloc[-2]:
            continue
        w = _to_weekly(g)
        if len(w) < 14:
            continue
        prev3 = w.iloc[-4:-1]
        hi3 = prev3["high"].max()
        lo3 = prev3["low"].min()
        if lo3 <= 0 or not ((hi3 / lo3) < 1.15):
            continue
        wvol = w["volume"]
        wvol_sma10 = wvol.rolling(10).mean()
        if pd.isna(wvol_sma10.iloc[-2]) or not (wvol.iloc[-2] < wvol_sma10.iloc[-2]):
            continue
        passed_rs = False
        if len(c) > 175:
            stock_ratio = last_close / float(c.iloc[-176])
            if (stock_ratio / RS175_DIV - 1) > -0.5:
                passed_rs = True
        if not passed_rs and len(c) > 123:
            stock_ratio = last_close / float(c.iloc[-124])
            if (stock_ratio / RS123_DIV - 1) > -0.5:
                passed_rs = True
        if not passed_rs:
            continue
        rng = (hi3 - lo3) / prev3["close"].mean() * 100
        as_of = g.iloc[-1]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(last_close, 2),
                "ratio_3w": round(float(hi3 / lo3), 3),
                "range_3w_pct": round(float(rng), 2),
            }
        )
    return out


def upsert_tight_base_3w_alert(alert: dict) -> None:
    stmt = pg_insert(TightBase3wAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=TIGHT_BASE_3W_ENGINE_VERSION,
        close=alert["close"],
        ratio_3w=alert["ratio_3w"],
        range_3w_pct=alert["range_3w_pct"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "ratio_3w": stmt.excluded.ratio_3w,
            "range_3w_pct": stmt.excluded.range_3w_pct,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_tight_base_3w_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_tight_base_3w_alerts()

    for alert in alerts:
        try:
            upsert_tight_base_3w_alert(alert)
            ok += 1
        except Exception:
            logger.exception("3w tight base upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("3w tight base scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's Prev 3W Tight Base tile
# ---------------------------------------------------------------------------

def get_tight_base_3w_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.tight_base_3w_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, ratio_3w, range_3w_pct
                FROM india.tight_base_3w_alerts
                WHERE as_of_date = :d
                ORDER BY range_3w_pct ASC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
