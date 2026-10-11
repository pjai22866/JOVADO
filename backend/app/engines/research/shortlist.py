"""Shortlist scan -- a direct port of TAOS's my_scanners.py::
scan_shortlist (SCANNER_REGISTRY["Shortlist Scan"]). TAOS's own
docstring: the ATR-contraction ("calm/coiling") sibling of scan_setup,
using the "intended" extension math (close-sma)/atr (as opposed to
scan_setup's docstring note about Chartink's literal precedence quirk
-- both scanners' actual CODE uses the same parenthesized (close-sma)/atr
form; only the docstrings' framing differs). Decision logic is
otherwise unchanged from the original; only the database mechanics
differ (SQLite -> Postgres) plus the same universe substitution the
other ports made. Full-history load per the standing policy (same
reasoning as setup.py).

Original conditions, preserved exactly (differences from scan_setup
noted):
  - full history per symbol, need >= 105 rows.  SMA200 is optional because
    the Chartink trend rule permits the SMA100 branch on its own.
  - sma20/50/100/200, turn_sma100/20, atr1/5/20/50, rsi7 -- same as
    scan_setup
  - today's sma100, turn_sma100, turn_sma20, atr50, atr20, atr5, rsi7,
    sma20 and sma50 must be non-NaN (note: atr5 IS in this NaN check, unlike
    scan_setup's).  A missing SMA200 is allowed when SMA100 passes.
  - turn_sma100 > min_turnover AND turn_sma20 > min_turnover, default
    200,000,000 (same default as scan_setup)
  - downtrend-streak exclusion (extra term vs scan_setup): if the same
    20-day sma20<sma50 / sma50-falling streaks hold AND
    today.close < (sma50 - atr50) AND today.close < sma50 -- skip
  - trend (looser than scan_setup -- no sma50 requirement here):
    today.close > sma100 OR today.close > sma200
  - ATR CONTRACTION (opposite of scan_setup's expansion):
    contract_a = atr1 < 0.5*atr50 OR atr1 < 0.5*atr20 OR atr1 < 0.5*atr5
    inside_ish = today.close < yesterday.high AND today.close > yesterday.low
    contract_b = inside_ish AND (atr1 < 0.75*atr50 OR atr1 < 0.75*atr20
                 OR atr1 < 0.75*atr5)
    need contract_a OR contract_b
  - extension: (close - sma50)/atr50 < 2.5 OR (close - sma20)/atr20 < 2.5
  - yesterday's rsi7 < 60
Output rows carry rsi7_yesterday, turnover_cr (= turn_sma20/1e7);
sorted by turnover_cr descending, same as TAOS's own scan_shortlist.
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
from app.db.models.shortlist_alert import ShortlistAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

SHORTLIST_ENGINE_VERSION = "1.1.0-chartink-sma100-or-sma200"

MIN_TURNOVER = 200_000_000  # matches scan_shortlist's own default


def _atr(g: pd.DataFrame, n: int) -> pd.Series:
    """Same as TAOS's own atr(): true range, rolling mean over n."""
    h, l, c = g["high"], g["low"], g["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def _wilder_rsi(close: pd.Series, n: int = 7) -> pd.Series:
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
                SELECT symbol, date, high, low, close, volume
                FROM india.prices
                ORDER BY symbol, date
                """
            ),
            con,
        )
    excluded = get_etf_excluded_symbols()
    return df[~df["symbol"].isin(excluded)].reset_index(drop=True)


def compute_shortlist_alerts(min_turnover: float = MIN_TURNOVER) -> list[dict]:
    """Same per-symbol logic as scan_shortlist(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        # Trend is close > SMA100 OR close > SMA200.  Do not reject a valid
        # SMA100 branch merely because this symbol has not completed 200 bars.
        if len(g) < 105:
            continue
        c, h, l, v = g["close"], g["high"], g["low"], g["volume"]
        sma20 = c.rolling(20).mean()
        sma50 = c.rolling(50).mean()
        sma100 = c.rolling(100).mean()
        sma200 = c.rolling(200).mean()
        turn = v * c
        turn_sma100 = turn.rolling(100).mean()
        turn_sma20 = turn.rolling(20).mean()
        atr1 = _atr(g, 1)
        atr5 = _atr(g, 5)
        atr20 = _atr(g, 20)
        atr50 = _atr(g, 50)
        rsi7 = _wilder_rsi(c, 7)
        i = -1
        if any(
            pd.isna(x.iloc[i])
            for x in [sma100, turn_sma100, turn_sma20, atr50, atr20, atr5, rsi7, sma20, sma50]
        ):
            continue
        if not (turn_sma100.iloc[i] > min_turnover and turn_sma20.iloc[i] > min_turnover):
            continue
        streak_cross = (sma20 < sma50).tail(20).sum() >= 20
        streak_fall = (sma50 < sma50.shift(1)).tail(20).sum() >= 20
        if streak_cross and streak_fall and (c.iloc[i] < (sma50.iloc[i] - atr50.iloc[i])) and (c.iloc[i] < sma50.iloc[i]):
            continue
        if not (c.iloc[i] > sma100.iloc[i] or c.iloc[i] > sma200.iloc[i]):
            continue
        contract_a = (
            atr1.iloc[i] < 0.5 * atr50.iloc[i]
            or atr1.iloc[i] < 0.5 * atr20.iloc[i]
            or atr1.iloc[i] < 0.5 * atr5.iloc[i]
        )
        inside_ish = (c.iloc[i] < h.iloc[i - 1]) and (c.iloc[i] > l.iloc[i - 1])
        contract_b = inside_ish and (
            atr1.iloc[i] < 0.75 * atr50.iloc[i]
            or atr1.iloc[i] < 0.75 * atr20.iloc[i]
            or atr1.iloc[i] < 0.75 * atr5.iloc[i]
        )
        if not (contract_a or contract_b):
            continue
        ext1 = ((c.iloc[i] - sma50.iloc[i]) / atr50.iloc[i]) < 2.5
        ext2 = ((c.iloc[i] - sma20.iloc[i]) / atr20.iloc[i]) < 2.5
        if not (ext1 or ext2):
            continue
        if not (rsi7.iloc[i - 1] < 60):
            continue
        as_of = g.iloc[i]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(c.iloc[i]), 2),
                "rsi7_yesterday": round(float(rsi7.iloc[i - 1]), 2),
                "turnover_cr": round(float(turn_sma20.iloc[i]) / 1e7, 1),
            }
        )
    return out


def upsert_shortlist_alert(alert: dict) -> None:
    stmt = pg_insert(ShortlistAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=SHORTLIST_ENGINE_VERSION,
        close=alert["close"],
        rsi7_yesterday=alert["rsi7_yesterday"],
        turnover_cr=alert["turnover_cr"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "rsi7_yesterday": stmt.excluded.rsi7_yesterday,
            "turnover_cr": stmt.excluded.turnover_cr,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_shortlist_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_shortlist_alerts()

    for alert in alerts:
        try:
            upsert_shortlist_alert(alert)
            ok += 1
        except Exception:
            logger.exception("shortlist upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("shortlist scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's Shortlist tile
# ---------------------------------------------------------------------------

def get_shortlist_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.shortlist_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, rsi7_yesterday, turnover_cr
                FROM india.shortlist_alerts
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
