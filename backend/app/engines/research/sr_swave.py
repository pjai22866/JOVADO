"""SR Trading (S Wave) scan -- a direct port of TAOS's my_scanners.py::
scan_sr_swave (SCANNER_REGISTRY["SR Trading (S Wave)"]). A multi-
timeframe RSI(9)-vs-WMA(21-of-RSI) confluence: daily, weekly, and
monthly RSI(9) must all sit above their own WMA(21) of RSI, all three
must be rising day/week/month-over-period, and all three must be above
50. Decision logic is unchanged from the original; only the database
mechanics differ (SQLite -> Postgres) plus the same universe
substitution the other ports made.

TAOS's own scan_sr_swave() uses _load_prices_deep() rather than the
plain load_prices() every other scanner uses: it unions TAOS's own
bt_prices (multi-year yfinance history) with prices (the current daily
bhavcopy), keeping the `prices` row on any symbol+date overlap ("recent
`prices` wins"). TAOS's own docstring: this exists because monthly
WMA(21) needs a long lookback (21+ months of monthly bars, each built
from years of daily data) that the plain daily table alone may not
reach for every symbol. Quantora already syncs an equivalent
india.bt_prices table (see app/db/models/prices.py's BtPrice, "matching
the existing SQLite design 1:1") -- this port replicates the exact same
union + de-duplication (prices wins on overlap) against
india.bt_prices UNION india.prices.

_wma(series, n) replicates TAOS's own weighted-moving-average helper
exactly: linear weights 1..n, applied as a rolling dot product (NaN if
any value in the window is NaN).

Full-history load (no calendar cutoff) per the standing policy --
already necessary here given the deep-merge requirement, and consistent
with every other full-history port.

Original conditions, preserved exactly:
  - merged (bt_prices ∪ prices, prices wins) history per symbol, need
    >= 100 daily rows
  - mean daily volume of the trailing 20 rows (including today) >=
    min_vol, default 1,000,000 (TAOS's own global MIN_VOL)
  - daily: rsi9_d = Wilder RSI(9) of close; wma21_d = _wma(rsi9_d, 21)
  - weekly: w = to_weekly(daily), need >= 25 weekly rows;
    rsi9_w = Wilder RSI(9) of weekly close; wma21_w = _wma(rsi9_w, 21)
  - monthly: m = to_monthly(daily), need >= 25 monthly rows;
    rsi9_m = Wilder RSI(9) of monthly close; wma21_m = _wma(rsi9_m, 21)
  - today's d_rsi/d_wma, w_rsi/w_wma, m_rsi/m_wma must all be non-NaN
  - confluence: d_rsi > d_wma AND w_rsi > w_wma AND m_rsi > m_wma
  - rising: d_rsi > yesterday's d_rsi AND w_rsi > last week's w_rsi AND
    m_rsi > last month's m_rsi
  - strength: d_rsi > 50 AND w_rsi > 50 AND m_rsi > 50
Output rows carry rsi9_daily, rsi9_weekly, rsi9_monthly; sorted by
rsi9_monthly descending, same as TAOS's own scan_sr_swave.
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
from app.db.models.sr_swave_alert import SrSwaveAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

SR_SWAVE_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_VOL = 1_000_000  # matches TAOS's own global MIN_VOL default


def _wilder_rsi(close: pd.Series, n: int = 9) -> pd.Series:
    """Same as TAOS's own _wilder_rsi(): exponential smoothing."""
    delta = close.diff()
    gain = delta.where(delta > 0, 0.0).ewm(alpha=1.0 / n, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0.0)).ewm(alpha=1.0 / n, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def _wma(series: pd.Series, n: int = 21) -> pd.Series:
    """Same as TAOS's own _wma(): linear-weighted moving average."""
    weights = np.arange(1, n + 1)
    return series.rolling(n).apply(
        lambda x: np.dot(x, weights) / weights.sum() if not np.isnan(x).any() else np.nan,
        raw=True,
    )


def _load_all_prices_deep() -> pd.DataFrame:
    """Same merge as TAOS's own _load_prices_deep(): bt_prices ∪ prices,
    with prices winning on any symbol+date overlap."""
    with engine.connect() as con:
        bt = pd.read_sql(
            text("SELECT symbol, date, open, high, low, close, volume FROM india.bt_prices"),
            con,
        )
        cur = pd.read_sql(
            text("SELECT symbol, date, open, high, low, close, volume FROM india.prices"),
            con,
        )
    both = pd.concat([bt, cur], ignore_index=True)
    both["date"] = pd.to_datetime(both["date"])
    both = both.drop_duplicates(subset=["symbol", "date"], keep="last")
    both = both.sort_values(["symbol", "date"]).reset_index(drop=True)
    excluded = get_etf_excluded_symbols()
    return both[~both["symbol"].isin(excluded)].reset_index(drop=True)


def _to_weekly(g: pd.DataFrame) -> pd.DataFrame:
    """Same as TAOS's own to_weekly(): week ends Friday."""
    g = g.set_index("date").sort_index()
    w = g.resample("W-FRI").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    ).dropna()
    return w.reset_index()


def _to_monthly(g: pd.DataFrame) -> pd.DataFrame:
    """Same as TAOS's own to_monthly()."""
    g = g.set_index("date").sort_index()
    m = g.resample("ME").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    ).dropna()
    return m.reset_index()


def compute_sr_swave_alerts(min_vol: float = MIN_VOL) -> list[dict]:
    """Same per-symbol logic as scan_sr_swave(), operating on the
    already-loaded deep-merged frame instead of re-querying per symbol."""
    df = _load_all_prices_deep()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 100:
            continue
        if g["volume"].tail(20).mean() < min_vol:
            continue
        g = g.copy()
        g["rsi9_d"] = _wilder_rsi(g["close"], 9)
        g["wma21_d"] = _wma(g["rsi9_d"], 21)
        w = _to_weekly(g)
        if len(w) < 25:
            continue
        w["rsi9_w"] = _wilder_rsi(w["close"], 9)
        w["wma21_w"] = _wma(w["rsi9_w"], 21)
        m = _to_monthly(g)
        if len(m) < 25:
            continue
        m["rsi9_m"] = _wilder_rsi(m["close"], 9)
        m["wma21_m"] = _wma(m["rsi9_m"], 21)

        try:
            d_rsi = g["rsi9_d"].iloc[-1]
            d_wma = g["wma21_d"].iloc[-1]
            d_prev = g["rsi9_d"].iloc[-2]
            w_rsi = w["rsi9_w"].iloc[-1]
            w_wma = w["wma21_w"].iloc[-1]
            w_prev = w["rsi9_w"].iloc[-2]
            m_rsi = m["rsi9_m"].iloc[-1]
            m_wma = m["wma21_m"].iloc[-1]
            m_prev = m["rsi9_m"].iloc[-2]
        except Exception:
            continue
        if any(pd.isna(x) for x in [d_rsi, d_wma, w_rsi, w_wma, m_rsi, m_wma]):
            continue
        if not (d_rsi > d_wma and w_rsi > w_wma and m_rsi > m_wma):
            continue
        if not (d_rsi > d_prev and w_rsi > w_prev and m_rsi > m_prev):
            continue
        if not (d_rsi > 50 and w_rsi > 50 and m_rsi > 50):
            continue
        as_of = g.iloc[-1]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(g.iloc[-1]["close"]), 2),
                "rsi9_daily": round(float(d_rsi), 1),
                "rsi9_weekly": round(float(w_rsi), 1),
                "rsi9_monthly": round(float(m_rsi), 1),
            }
        )
    return out


def upsert_sr_swave_alert(alert: dict) -> None:
    stmt = pg_insert(SrSwaveAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=SR_SWAVE_ENGINE_VERSION,
        close=alert["close"],
        rsi9_daily=alert["rsi9_daily"],
        rsi9_weekly=alert["rsi9_weekly"],
        rsi9_monthly=alert["rsi9_monthly"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "rsi9_daily": stmt.excluded.rsi9_daily,
            "rsi9_weekly": stmt.excluded.rsi9_weekly,
            "rsi9_monthly": stmt.excluded.rsi9_monthly,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_sr_swave_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_sr_swave_alerts()

    for alert in alerts:
        try:
            upsert_sr_swave_alert(alert)
            ok += 1
        except Exception:
            logger.exception("sr swave upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("sr swave scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's S/R Swing Wave tile
# ---------------------------------------------------------------------------

def get_sr_swave_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.sr_swave_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, rsi9_daily, rsi9_weekly, rsi9_monthly
                FROM india.sr_swave_alerts
                WHERE as_of_date = :d
                ORDER BY rsi9_monthly DESC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
