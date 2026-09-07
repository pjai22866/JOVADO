"""CSS scan -- a direct port of TAOS's my_scanners.py::scan_css
(SCANNER_REGISTRY["CSS Scan"]). Decision logic (3 conditions: exclude a
hard-pullback-after-uptrend streak, RSI(5) > 30, exclude a 15-day
streak of being above all three MAs) is unchanged from the original;
only the database mechanics differ (SQLite -> Postgres) plus the same
universe substitution the other ports made. TAOS's own docstring: no
liquidity floor by default (min_vol=0), runs on the whole universe.
Full-history load per the standing policy (SMA200/ATR50 are long-window
rolling computations exposed to the same trading-gap risk already
confirmed real in several earlier ports).

No output sort -- TAOS's own scan_css returns pd.DataFrame(out)
unsorted, which is really "natural pandas groupby('symbol') iteration
order" -- alphabetical by symbol, since groupby sorts by key by
default. Preserved by sorting on symbol ascending here.

Original conditions, preserved exactly:
  - full history per symbol, need >= 205 rows
  - no liquidity floor (min_vol=0 in TAOS's own default)
  - sma20/50/200 = rolling(20/50/200).mean() of close
  - atr50 = atr(g, 50)
  - rsi5 = Wilder RSI(5) of close
  - today's sma20, sma50, sma200, atr50, rsi5 must all be non-NaN
  - condition 1 (exclusion): if sma20 was rising for all of the last 20
    rows AND sma50 was rising for all of the last 20 rows AND
    today.close < (sma50 - atr50) AND today.close < (sma20 - atr50)
    -- skip (hard pullback after an uptrend)
  - condition 2: rsi5 > 30
  - condition 3 (exclusion): if close was above sma20 for all of the
    last 15 rows AND above sma50 for all of the last 15 rows AND above
    sma200 for all of the last 15 rows -- skip (already extended)
Output rows carry rsi5, sma50; no sort in TAOS's own scan_css (natural
symbol-alphabetical order from groupby, replicated here).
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
from app.db.models.css_alert import CssAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

CSS_ENGINE_VERSION = "1.0.0-quantora-1"


def _atr(g: pd.DataFrame, n: int) -> pd.Series:
    """Same as TAOS's own atr(): true range, rolling mean over n."""
    h, l, c = g["high"], g["low"], g["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def _wilder_rsi(close: pd.Series, n: int = 5) -> pd.Series:
    """Same as TAOS's own _wilder_rsi(): exponential smoothing."""
    delta = close.diff()
    gain = delta.where(delta > 0, 0.0).ewm(alpha=1.0 / n, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0.0)).ewm(alpha=1.0 / n, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def _load_all_prices() -> pd.DataFrame:
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                """
                SELECT symbol, date, high, low, close
                FROM india.prices
                ORDER BY symbol, date
                """
            ),
            con,
        )
    excluded = get_etf_excluded_symbols()
    return df[~df["symbol"].isin(excluded)].reset_index(drop=True)


def compute_css_alerts() -> list[dict]:
    """Same per-symbol logic as scan_css(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 205:
            continue
        c = g["close"]
        sma20 = c.rolling(20).mean()
        sma50 = c.rolling(50).mean()
        sma200 = c.rolling(200).mean()
        atr50 = _atr(g, 50)
        rsi5 = _wilder_rsi(c, 5)
        i = -1
        if any(pd.isna(x.iloc[i]) for x in [sma20, sma50, sma200, atr50, rsi5]):
            continue
        s_sma20_rise = (sma20 > sma20.shift(1)).tail(20).sum() >= 20
        s_sma50_rise = (sma50 > sma50.shift(1)).tail(20).sum() >= 20
        cond1_exclude = (
            s_sma20_rise
            and s_sma50_rise
            and c.iloc[i] < (sma50.iloc[i] - atr50.iloc[i])
            and c.iloc[i] < (sma20.iloc[i] - atr50.iloc[i])
        )
        if cond1_exclude:
            continue
        if not (rsi5.iloc[i] > 30):
            continue
        s_above20 = (c > sma20).tail(15).sum() >= 15
        s_above50 = (c > sma50).tail(15).sum() >= 15
        s_above200 = (c > sma200).tail(15).sum() >= 15
        cond3_exclude = s_above20 and s_above50 and s_above200
        if cond3_exclude:
            continue
        as_of = g.iloc[i]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(c.iloc[i]), 2),
                "rsi5": round(float(rsi5.iloc[i]), 2),
                "sma50": round(float(sma50.iloc[i]), 2),
            }
        )
    return out


def upsert_css_alert(alert: dict) -> None:
    stmt = pg_insert(CssAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=CSS_ENGINE_VERSION,
        close=alert["close"],
        rsi5=alert["rsi5"],
        sma50=alert["sma50"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "rsi5": stmt.excluded.rsi5,
            "sma50": stmt.excluded.sma50,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_css_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_css_alerts()

    for alert in alerts:
        try:
            upsert_css_alert(alert)
            ok += 1
        except Exception:
            logger.exception("css upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("css scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's CSS tile
# ---------------------------------------------------------------------------

def get_css_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.css_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, rsi5, sma50
                FROM india.css_alerts
                WHERE as_of_date = :d
                ORDER BY symbol ASC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
