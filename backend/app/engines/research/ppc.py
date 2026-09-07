"""PPC (Power Candle) scan -- a direct port of TAOS's my_scanners.py::
scan_ppc (SCANNER_REGISTRY["PPC Scan"]). Decision logic (up day above
SMA200 on liquid turnover, ATR range expansion, volume pickup, strong
close in the top 35% of the day's range) is unchanged from the
original; only the database mechanics differ (SQLite -> Postgres) plus
the same universe substitution the other ports made. Full-history load
per the standing policy (SMA200/turnover-SMA100/ATR100 are all
long-window rolling computations exposed to the same trading-gap risk
already confirmed real in several earlier ports).

atr(g, n) replicates TAOS's own helper exactly: true range =
max(high-low, |high-prev_close|, |low-prev_close|), rolling mean over n.
atr(g, 1) is just today's true range (rolling(1) is a no-op mean).

Original conditions, preserved exactly:
  - full history per symbol, need >= 205 rows
  - mean volume of the trailing 20 rows (including today) >= min_vol,
    default 50,000 (TAOS's own scan_ppc default, distinct from global
    MIN_VOL)
  - sma200 = rolling(200).mean() of close
  - turn_sma50/turn_sma100 = rolling(50)/(100).mean() of volume*close
  - atr1/atr20/atr100 = atr(g,1)/atr(g,20)/atr(g,100)
  - vsma20/vsma100 = rolling(20)/(100).mean() of volume
  - today's sma200, turn_sma50, turn_sma100, atr20, atr100, vsma20,
    vsma100 must all be non-NaN
  - today.close > yesterday.close (up day)
  - today.close > sma200 (above the 200-day average)
  - turn_sma50 > min_turnover AND turn_sma100 > min_turnover, default
    700,000,000 (TAOS's own scan_ppc default)
  - atr1 > 1.2*atr20 OR atr1 > 1.2*atr100 (range expansion)
  - today.volume > 1.2*vsma20 OR today.volume > 1.2*vsma100 (volume pickup)
  - rng = today.high - today.low; skip if 0
  - today.close > today.low + 0.65*rng (strong close, top 35% of range)
Output rows carry close_pos (= (close-low)/rng), vol_x_avg (=
volume/vsma20), turnover_cr (= turn_sma50/1e7); sorted by vol_x_avg
descending, same as TAOS's own scan_ppc.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.ppc_alert import PpcAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

PPC_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_VOL = 50_000  # matches scan_ppc's own default (distinct from global MIN_VOL)
MIN_TURNOVER = 700_000_000  # matches scan_ppc's own default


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


def compute_ppc_alerts(min_vol: float = MIN_VOL, min_turnover: float = MIN_TURNOVER) -> list[dict]:
    """Same per-symbol logic as scan_ppc(), operating on the
    already-loaded full-history frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 205:
            continue
        if min_vol and g["volume"].tail(20).mean() < min_vol:
            continue
        c, h, l, v = g["close"], g["high"], g["low"], g["volume"]
        sma200 = c.rolling(200).mean()
        turn = v * c
        turn_sma50 = turn.rolling(50).mean()
        turn_sma100 = turn.rolling(100).mean()
        atr1 = _atr(g, 1)
        atr20 = _atr(g, 20)
        atr100 = _atr(g, 100)
        vsma20 = v.rolling(20).mean()
        vsma100 = v.rolling(100).mean()
        i = -1
        if any(pd.isna(x.iloc[i]) for x in [sma200, turn_sma50, turn_sma100, atr20, atr100, vsma20, vsma100]):
            continue
        if not (c.iloc[i] > c.iloc[i - 1]):
            continue
        if not (c.iloc[i] > sma200.iloc[i]):
            continue
        if not (turn_sma50.iloc[i] > min_turnover and turn_sma100.iloc[i] > min_turnover):
            continue
        if not (atr1.iloc[i] > 1.2 * atr20.iloc[i] or atr1.iloc[i] > 1.2 * atr100.iloc[i]):
            continue
        if not (v.iloc[i] > 1.2 * vsma20.iloc[i] or v.iloc[i] > 1.2 * vsma100.iloc[i]):
            continue
        rng = h.iloc[i] - l.iloc[i]
        if rng == 0:
            continue
        pos = (c.iloc[i] - l.iloc[i]) / rng
        if not (c.iloc[i] > l.iloc[i] + 0.65 * rng):
            continue
        as_of = g.iloc[i]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(c.iloc[i]), 2),
                "close_pos": round(float(pos), 2),
                "vol_x_avg": round(float(v.iloc[i] / vsma20.iloc[i]), 2),
                "turnover_cr": round(float(turn_sma50.iloc[i]) / 1e7, 1),
            }
        )
    return out


def upsert_ppc_alert(alert: dict) -> None:
    stmt = pg_insert(PpcAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=PPC_ENGINE_VERSION,
        close=alert["close"],
        close_pos=alert["close_pos"],
        vol_x_avg=alert["vol_x_avg"],
        turnover_cr=alert["turnover_cr"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "close_pos": stmt.excluded.close_pos,
            "vol_x_avg": stmt.excluded.vol_x_avg,
            "turnover_cr": stmt.excluded.turnover_cr,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_ppc_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_ppc_alerts()

    for alert in alerts:
        try:
            upsert_ppc_alert(alert)
            ok += 1
        except Exception:
            logger.exception("ppc upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("ppc scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's PPC tile
# ---------------------------------------------------------------------------

def get_ppc_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.ppc_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, close_pos, vol_x_avg, turnover_cr
                FROM india.ppc_alerts
                WHERE as_of_date = :d
                ORDER BY vol_x_avg DESC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
