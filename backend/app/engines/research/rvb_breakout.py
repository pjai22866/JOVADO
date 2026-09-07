"""RVB Breakout scan -- a direct port of TAOS's my_scanners.py::
scan_rvb_breakout (SCANNER_REGISTRY["RVB Breakout"]). TAOS's own
docstring: a custom smoothed volatility band (EMA of close, offset by
a smoothed mean-abs-deviation, each side then re-smoothed) that goes
flat for 4 days (contraction) before a fresh breakout above the upper
band. TAOS's own docstring also notes the original formula's
market-cap (>=300cr) filter isn't replicable here (no such data) and
is skipped -- that gap is TAOS's own documented limitation, preserved
as-is.

Decision logic is otherwise unchanged from the original; only the
database mechanics differ (SQLite -> Postgres) plus the same universe
substitution the other ports made. Full-history load per the standing
policy -- every one of ema20/dev/upper/lower is a full-history EWM
recursion (each stage builds on the previous), same reasoning as
twenty_ema.py.

Original conditions, preserved exactly:
  - full history per symbol, need >= 60 rows
  - mean volume of the trailing 20 rows (including today) >= min_vol,
    default 1,000,000 (TAOS's own global MIN_VOL)
  - ema20 = EWM(span=20, adjust=False) of close
  - dev = EWM(span=20, adjust=False) of |close - ema20|
  - upper = EWM(span=20, adjust=False) of max(close, ema20 + dev)
  - lower = EWM(span=20, adjust=False) of min(close, ema20 - dev)
  - today's upper/lower must be non-NaN
  - today.close > today.upper (breakout)
  - yesterday.close <= yesterday.upper (fresh -- wasn't already above)
  - contraction: for each of the 4 days ending yesterday, upper must be
    flat-or-falling (upper <= upper.shift(1)) AND lower must be
    flat-or-rising (lower >= lower.shift(1)) -- all 4 of the last 4
    days (positions -5:-1) must satisfy both
Output rows carry upper_band, lower_band, band_width_pct (=
(upper-lower)/close*100); sorted by band_width_pct ascending, same as
TAOS's own scan_rvb_breakout (tightest band first).
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.rvb_breakout_alert import RvbBreakoutAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

RVB_BREAKOUT_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_VOL = 1_000_000  # matches TAOS's own global MIN_VOL default


def _load_all_prices() -> pd.DataFrame:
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


def compute_rvb_breakout_alerts(min_vol: float = MIN_VOL) -> list[dict]:
    """Same per-symbol logic as scan_rvb_breakout(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 60:
            continue
        if min_vol and g["volume"].tail(20).mean() < min_vol:
            continue
        c = g["close"]
        ema20 = c.ewm(span=20, adjust=False).mean()
        dev = (c - ema20).abs().ewm(span=20, adjust=False).mean()
        upper = (np.maximum(c, ema20 + dev)).ewm(span=20, adjust=False).mean()
        lower = (np.minimum(c, ema20 - dev)).ewm(span=20, adjust=False).mean()
        if pd.isna(upper.iloc[-1]) or pd.isna(lower.iloc[-1]):
            continue
        if not (c.iloc[-1] > upper.iloc[-1]):
            continue
        if not (c.iloc[-2] <= upper.iloc[-2]):
            continue
        upper_flat = upper <= upper.shift(1)
        lower_flat = lower >= lower.shift(1)
        if upper_flat.iloc[-5:-1].sum() != 4:
            continue
        if lower_flat.iloc[-5:-1].sum() != 4:
            continue
        band_width = (upper.iloc[-1] - lower.iloc[-1]) / c.iloc[-1] * 100
        as_of = g.iloc[-1]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(c.iloc[-1]), 2),
                "upper_band": round(float(upper.iloc[-1]), 2),
                "lower_band": round(float(lower.iloc[-1]), 2),
                "band_width_pct": round(float(band_width), 2),
            }
        )
    return out


def upsert_rvb_breakout_alert(alert: dict) -> None:
    stmt = pg_insert(RvbBreakoutAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=RVB_BREAKOUT_ENGINE_VERSION,
        close=alert["close"],
        upper_band=alert["upper_band"],
        lower_band=alert["lower_band"],
        band_width_pct=alert["band_width_pct"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "upper_band": stmt.excluded.upper_band,
            "lower_band": stmt.excluded.lower_band,
            "band_width_pct": stmt.excluded.band_width_pct,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_rvb_breakout_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_rvb_breakout_alerts()

    for alert in alerts:
        try:
            upsert_rvb_breakout_alert(alert)
            ok += 1
        except Exception:
            logger.exception("rvb breakout upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("rvb breakout scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's RVB Breakout tile
# ---------------------------------------------------------------------------

def get_rvb_breakout_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.rvb_breakout_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, upper_band, lower_band, band_width_pct
                FROM india.rvb_breakout_alerts
                WHERE as_of_date = :d
                ORDER BY band_width_pct ASC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
