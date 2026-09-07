"""Big Movers scan -- a direct port of TAOS's my_scanners.py::
scan_big_movers (SCANNER_REGISTRY["Big Movers"]). Decision logic (up
70%+ from the 126-day low, on liquid turnover) is unchanged from the
original; only the database mechanics differ (SQLite -> Postgres) plus
the same universe substitution the other ports made.

This scanner's rolling windows (turnover SMA 50/100, 126-day low) only
ever read the trailing N *rows* ending at today, which looked like a
safe bounded-calendar-day case (same reasoning as daily_breakout.py).
It isn't: verification against TAOS's live output found several
symbols (e.g. AVADHSUGAR, BHAGYANGR, SIGMAADV, MTARTECH) with fresh
sync data but sparse/gappy trading -- fewer than 130 rows fall inside
any reasonable fixed calendar-day cutoff even though their true
row count (TAOS's own len(g)) clears 130. A calendar window sized for
"normal" trading density silently truncates these. Loading full
history (same as twenty_ema.py / ipo.py / cup_pattern.py) avoids
guessing at a window size that's safe for every symbol's trading
density.

Original conditions, preserved exactly:
  - trailing window per symbol, need >= 130 rows
  - turnover = volume * close
  - turn_sma50 = rolling(50).mean(), turn_sma100 = rolling(100).mean()
    (both evaluated at today, non-NaN)
  - turn_sma50[today] > min_turnover AND turn_sma100[today] > min_turnover,
    default 70,000,000 (TAOS's own scan_big_movers default)
  - low_126 = min(low) over the trailing 126 rows
  - today.close > 1.7 * low_126
Output rows carry low_126d, x_from_low (close/low_126), turnover_cr
(turn_sma50/1e7); sorted by x_from_low descending, same as TAOS's own
scan_big_movers.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.big_movers_alert import BigMoversAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

BIG_MOVERS_ENGINE_VERSION = "1.0.0-quantora-1"

MIN_TURNOVER = 70_000_000  # matches scan_big_movers's own default


def _load_all_prices() -> pd.DataFrame:
    """No calendar cutoff -- see module docstring: a fixed window isn't
    safe for symbols with sparse/gappy trading."""
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                """
                SELECT symbol, date, low, close, volume
                FROM india.prices
                ORDER BY symbol, date
                """
            ),
            con,
        )
    excluded = get_etf_excluded_symbols()
    return df[~df["symbol"].isin(excluded)].reset_index(drop=True)


def compute_big_movers_alerts(min_turnover: float = MIN_TURNOVER) -> list[dict]:
    """Same per-symbol logic as scan_big_movers(), operating on the
    already-loaded recent-prices frame instead of re-querying per symbol."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 130:
            continue
        c, v = g["close"], g["volume"]
        turn = v * c
        turn_sma50 = turn.rolling(50).mean()
        turn_sma100 = turn.rolling(100).mean()
        if pd.isna(turn_sma50.iloc[-1]) or pd.isna(turn_sma100.iloc[-1]):
            continue
        if not (turn_sma50.iloc[-1] > min_turnover and turn_sma100.iloc[-1] > min_turnover):
            continue
        low_126 = g["low"].tail(126).min()
        last_close = float(c.iloc[-1])
        if not (last_close > 1.7 * low_126):
            continue
        as_of = g.iloc[-1]["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(last_close, 2),
                "low_126d": round(float(low_126), 2),
                "x_from_low": round(float(last_close / low_126), 2),
                "turnover_cr": round(float(turn_sma50.iloc[-1]) / 1e7, 1),
            }
        )
    return out


def upsert_big_movers_alert(alert: dict) -> None:
    stmt = pg_insert(BigMoversAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=BIG_MOVERS_ENGINE_VERSION,
        close=alert["close"],
        low_126d=alert["low_126d"],
        x_from_low=alert["x_from_low"],
        turnover_cr=alert["turnover_cr"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "low_126d": stmt.excluded.low_126d,
            "x_from_low": stmt.excluded.x_from_low,
            "turnover_cr": stmt.excluded.turnover_cr,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_big_movers_scan() -> dict:
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_big_movers_alerts()

    for alert in alerts:
        try:
            upsert_big_movers_alert(alert)
            ok += 1
        except Exception:
            logger.exception("big movers upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("big movers scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's Big Movers tile
# ---------------------------------------------------------------------------

def get_big_movers_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.big_movers_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, low_126d, x_from_low, turnover_cr
                FROM india.big_movers_alerts
                WHERE as_of_date = :d
                ORDER BY x_from_low DESC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
