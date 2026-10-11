"""IND Strong scan -- a direct port of TAOS's my_scanners.py::
scan_ind_strong (SCANNER_REGISTRY["IND Strong Scan"]). Decision logic
(liquid turnover, downtrend-streak exclusion, above SMA100 or SMA200,
plus TAOS's own documented "condition 4") is unchanged from the
original; only the database mechanics differ (SQLite -> Postgres) plus
the same universe substitution the other ports made. Full-history load
per the standing policy (SMA200/turnover-SMA100/ATR50 are all
long-window rolling computations exposed to the same trading-gap risk
already confirmed real in several earlier ports).

TAOS's own docstring on "condition 4": a near-impossible contradictory
streak (close below SMA20 AND SMA50 for the last 15 rows, AND close
above SMA20 AND SMA50 for the last 30 rows) -- since the last 15 rows
are a subset of the last 30, this can essentially never be true.
Preserved exactly as TAOS wrote it; not simplified or removed, since
that would be a logic change, not a mechanics translation.

Original conditions, preserved exactly:
  - enough history for the 100-session turnover/SMA branch (>= 105 rows);
    SMA200 is evaluated only when it is available, because the trend rule is
    ``close > SMA100 OR close > SMA200``
  - no liquidity floor (min_vol=0 in TAOS's own default; TAOS's own
    docstring: min_vol is only a "share-volume backstop to drop dead
    stocks" and is off by default)
  - sma20/50/100/200 = rolling(20/50/100/200).mean() of close
  - turn_sma100/turn_sma20 = rolling(100)/(20).mean() of volume*close
  - atr50 = atr(g, 50)
  - today's sma100, turn_sma100, turn_sma20, atr50, sma20 and sma50 must be
    non-NaN; SMA200 may be unavailable for a newly listed stock
  - turn_sma100 > min_turnover AND turn_sma20 > min_turnover, default
    500,000,000 (TAOS's own scan_ind_strong default)
  - downtrend-streak exclusion: if (sma20<sma50) held for all of the
    last 20 rows AND sma50 was falling for all of the last 20 rows AND
    today.close < (sma50 - atr50) AND today.close < sma50 -- skip
  - trend: today.close > sma100 OR today.close > sma200
  - condition 4 (see above): if close was below sma20 for all of the
    last 15 rows AND below sma50 for all of the last 15 rows AND above
    sma20 for all of the last 30 rows AND above sma50 for all of the
    last 30 rows -- skip
Output rows carry turnover_cr (= turn_sma20/1e7); sorted by
turnover_cr descending, same as TAOS's own scan_ind_strong.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.ind_strong_alert import IndStrongAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

IND_STRONG_ENGINE_VERSION = "1.1.0-chartink-sma100-or-sma200"

MIN_TURNOVER = 500_000_000  # matches scan_ind_strong's own default


def _atr(g: pd.DataFrame, n: int) -> pd.Series:
    """Same as TAOS's own atr(): true range, rolling mean over n."""
    h, l, c = g["high"], g["low"], g["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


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


def compute_ind_strong_alerts(min_turnover: float = MIN_TURNOVER) -> list[dict]:
    """Same per-symbol logic as scan_ind_strong(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        # Chartink's trend test is SMA100 OR SMA200.  Requiring SMA200 here
        # would silently reject valid 100-to-199 session candidates.
        if len(g) < 105:
            continue
        c, v = g["close"], g["volume"]
        sma20 = c.rolling(20).mean()
        sma50 = c.rolling(50).mean()
        sma100 = c.rolling(100).mean()
        sma200 = c.rolling(200).mean()
        turn = v * c
        turn_sma100 = turn.rolling(100).mean()
        turn_sma20 = turn.rolling(20).mean()
        atr50 = _atr(g, 50)
        i = -1
        if any(pd.isna(x.iloc[i]) for x in [sma100, sma50, turn_sma100, turn_sma20, atr50, sma20]):
            continue
        if not (turn_sma100.iloc[i] > min_turnover and turn_sma20.iloc[i] > min_turnover):
            continue
        s_cross = (sma20 < sma50).tail(20).sum() >= 20
        s_fall = (sma50 < sma50.shift(1)).tail(20).sum() >= 20
        if s_cross and s_fall and (c.iloc[i] < (sma50.iloc[i] - atr50.iloc[i])) and (c.iloc[i] < sma50.iloc[i]):
            continue
        if not (c.iloc[i] > sma100.iloc[i] or c.iloc[i] > sma200.iloc[i]):
            continue
        s_below20_15 = (c < sma20).tail(15).sum() >= 15
        s_below50_15 = (c < sma50).tail(15).sum() >= 15
        s_above20_30 = (c > sma20).tail(30).sum() >= 30
        s_above50_30 = (c > sma50).tail(30).sum() >= 30
        if s_below20_15 and s_below50_15 and s_above20_30 and s_above50_30:
            continue
        as_of = g.iloc[i]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(c.iloc[i]), 2),
                "turnover_cr": round(float(turn_sma20.iloc[i]) / 1e7, 1),
            }
        )
    return out


def upsert_ind_strong_alert(alert: dict) -> None:
    stmt = pg_insert(IndStrongAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=IND_STRONG_ENGINE_VERSION,
        close=alert["close"],
        turnover_cr=alert["turnover_cr"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "turnover_cr": stmt.excluded.turnover_cr,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_ind_strong_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_ind_strong_alerts()

    for alert in alerts:
        try:
            upsert_ind_strong_alert(alert)
            ok += 1
        except Exception:
            logger.exception("ind strong upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("ind strong scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's Industry Strong tile
# ---------------------------------------------------------------------------

def get_ind_strong_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.ind_strong_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, turnover_cr
                FROM india.ind_strong_alerts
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
