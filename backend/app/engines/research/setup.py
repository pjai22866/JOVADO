"""Setup scan -- a direct port of TAOS's my_scanners.py::scan_setup
(SCANNER_REGISTRY["Setup Scan"]). Decision logic (liquid turnover,
downtrend-streak exclusion, above SMA50 and (SMA100 or SMA200), ATR
expansion, strong close, extension cap, yesterday's RSI(7) < 60) is
unchanged from the original; only the database mechanics differ
(SQLite -> Postgres) plus the same universe substitution the other
ports made. Full-history load per the standing policy (SMA200/turnover-
SMA100/ATR50 are all long-window rolling computations exposed to the
same trading-gap risk already confirmed real in several earlier ports).

TAOS's own docstring flags a deliberate note about the "extension"
term's operator precedence matching Chartink's literal output rather
than the "mathematically intended" form. The actual code, however,
already parenthesizes it as (close - sma) / atr -- this port replicates
the CODE exactly as written (the source of truth), not the docstring's
description of it: ext = (close - sma) / atr < 2.5, verbatim.

atr(g, n) and _wilder_rsi(close, n) replicate TAOS's own helpers
exactly (see ppc.py's _atr for the true-range definition; Wilder RSI
uses EWM with alpha=1/n, adjust=False on gains/losses).

Original conditions, preserved exactly:
  - full history per symbol, need >= 105 rows.  SMA200 is deliberately
    optional because the Chartink trend rule is SMA100 **or** SMA200.
  - sma20/50/100/200 = rolling(20/50/100/200).mean() of close
  - turn_sma100/turn_sma20 = rolling(100)/(20).mean() of volume*close
  - atr1/5/20/50 = atr(g,1)/(5)/(20)/(50)
  - rsi7 = Wilder RSI(7) of close
  - today's sma100, turn_sma100, turn_sma20, atr50, atr20, rsi7, sma20,
    sma50 must be non-NaN.  A missing SMA200 does not disqualify a stock
    when the SMA100 branch of the Chartink rule is valid.
  - turn_sma100 > min_turnover AND turn_sma20 > min_turnover, default
    200,000,000 (TAOS's own scan_setup default)
  - downtrend-streak exclusion: if (sma20 < sma50) held for all of the
    last 20 rows AND (sma50 falling day-over-day) held for all of the
    last 20 rows AND today.close < sma50 -- skip
  - trend: today.close > sma50 AND (today.close > sma100 OR
    today.close > sma200)
  - ATR expansion: atr1 > 0.85*atr50 OR atr1 > 0.85*atr20 OR
    atr1 > 0.85*atr5
  - strong close: rng = high - low;
    sc1 = (close > yesterday.close) AND (close > low + 0.4*rng);
    sc2 = close > low + 0.7*rng; need sc1 OR sc2
  - extension: (close - sma50)/atr50 < 2.5 OR (close - sma20)/atr20 < 2.5
  - yesterday's rsi7 < 60
Output rows carry rsi7_yesterday, turnover_cr (= turn_sma20/1e7);
sorted by turnover_cr descending, same as TAOS's own scan_setup.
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
from app.db.models.setup_alert import SetupAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

SETUP_ENGINE_VERSION = "1.1.0-chartink-sma100-or-sma200"

MIN_TURNOVER = 200_000_000  # matches scan_setup's own default


def _atr(g: pd.DataFrame, n: int) -> pd.Series:
    """Same as TAOS's own atr(): true range, rolling mean over n."""
    h, l, c = g["high"], g["low"], g["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def _wilder_rsi(close: pd.Series, n: int = 7) -> pd.Series:
    """Same as TAOS's own _wilder_rsi(): exponential smoothing, matches
    Chartink/TradingView."""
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


def compute_setup_alerts(min_turnover: float = MIN_TURNOVER) -> list[dict]:
    """Same per-symbol logic as scan_setup(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        # The Chartink trend condition is close > SMA50 and
        # (close > SMA100 OR close > SMA200).  Requiring 200 days here
        # incorrectly discards valid 100-199 day histories that satisfy the
        # SMA100 branch (notably recently listed stocks).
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
            for x in [sma100, turn_sma100, turn_sma20, atr50, atr20, rsi7, sma20, sma50]
        ):
            continue
        if not (turn_sma100.iloc[i] > min_turnover and turn_sma20.iloc[i] > min_turnover):
            continue
        streak_cross = (sma20 < sma50).tail(20).sum() >= 20
        streak_fall = (sma50 < sma50.shift(1)).tail(20).sum() >= 20
        if streak_cross and streak_fall and (c.iloc[i] < sma50.iloc[i]):
            continue
        if not (c.iloc[i] > sma50.iloc[i] and (c.iloc[i] > sma100.iloc[i] or c.iloc[i] > sma200.iloc[i])):
            continue
        if not (atr1.iloc[i] > 0.85 * atr50.iloc[i] or atr1.iloc[i] > 0.85 * atr20.iloc[i] or atr1.iloc[i] > 0.85 * atr5.iloc[i]):
            continue
        rng = h.iloc[i] - l.iloc[i]
        sc1 = (c.iloc[i] > c.iloc[i - 1]) and (c.iloc[i] > l.iloc[i] + 0.4 * rng)
        sc2 = c.iloc[i] > l.iloc[i] + 0.7 * rng
        if not (sc1 or sc2):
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


def upsert_setup_alert(alert: dict) -> None:
    stmt = pg_insert(SetupAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=SETUP_ENGINE_VERSION,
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


def run_setup_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_setup_alerts()

    for alert in alerts:
        try:
            upsert_setup_alert(alert)
            ok += 1
        except Exception:
            logger.exception("setup upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("setup scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's Setup tile
# ---------------------------------------------------------------------------

def get_setup_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.setup_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, rsi7_yesterday, turnover_cr
                FROM india.setup_alerts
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
