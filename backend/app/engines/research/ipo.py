"""IPO / New Listings scan — user-verified Chartink rule.

The rule is intentionally simple: today's close must exist and be positive,
while the close exactly 120 trading days ago must not exist/ be positive.
JOVADO's output is deliberately limited to listed stocks: ETFs and temporary
rights instruments are excluded even if a source scan returns them.

days_listed = the symbol's TOTAL row count in TAOS's own unbounded
load_prices() -- there is no bounded window to port mechanically (same
reasoning as twenty_ema.py's full-history load). This port loads each
qualifying symbol's full price history (symbol, date, close only --
scan_ipo applies no volume filter), same as TAOS's own load_prices().

Chartink-equivalent conditions:
  - today's close > 0
  - NOT (120 trading days ago close > 0)
  - no volume or equity-only filter
Output rows carry close (today's) and days_listed; sorted by
days_listed ascending, same as TAOS's own scan_ipo.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.ipo_alert import IpoAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

IPO_ENGINE_VERSION = "1.2.0-stock-only"

WINDOW = 120  # matches scan_ipo's own default
_RIGHTS_ISSUE_SYMBOL = re.compile(r"-RE\d*$", flags=re.IGNORECASE)


def _is_rights_issue(symbol: str) -> bool:
    return bool(_RIGHTS_ISSUE_SYMBOL.search(symbol))


def _load_all_prices() -> pd.DataFrame:
    """Load only listed-stock price series, excluding ETFs and rights issues."""
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                """
                SELECT symbol, date, close
                FROM india.prices
                ORDER BY symbol, date
                """
            ),
            con,
        )
    etfs = get_etf_excluded_symbols()
    is_rights = df["symbol"].astype(str).map(_is_rights_issue)
    return df[~df["symbol"].isin(etfs) & ~is_rights].reset_index(drop=True)


def compute_ipo_alerts(window: int = WINDOW) -> list[dict]:
    """Evaluate the supplied close-availability rule per price series."""
    df = _load_all_prices()
    out = []
    for sym, g in df.groupby("symbol"):
        g = g.sort_values("date").reset_index(drop=True)
        days_listed = len(g)
        if days_listed == 0:
            continue
        if days_listed > window:
            close_120_days_ago = float(g["close"].iloc[-(window + 1)])
            if close_120_days_ago > 0:
                continue
        last = g.iloc[-1]
        if pd.isna(last["close"]) or float(last["close"]) <= 0:
            continue
        as_of = last["date"]
        out.append(
            {
                "symbol": sym,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(last["close"]), 2),
                "days_listed": int(days_listed),
            }
        )
    return out


def upsert_ipo_alert(alert: dict) -> None:
    """Upserts on (symbol, as_of_date) -- same convention as
    upsert_ema20_alert()."""
    stmt = pg_insert(IpoAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=IPO_ENGINE_VERSION,
        close=alert["close"],
        days_listed=alert["days_listed"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "close": stmt.excluded.close,
            "days_listed": stmt.excluded.days_listed,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_ipo_scan() -> dict:
    """Orchestrator: compute today's IPO/new-listing hits across the
    whole (ETF-excluded) universe in one bulk pass, upsert each. Same
    resilience convention as the other daily batch jobs."""
    t0 = time.time()
    ok, failed = 0, 0
    alerts = compute_ipo_alerts()

    for alert in alerts:
        try:
            upsert_ipo_alert(alert)
            ok += 1
        except Exception:
            logger.exception("ipo upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"qualifying": len(alerts), "ok": ok, "failed": failed, "elapsed_sec": elapsed}
    logger.info("ipo scan complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan Hub's IPO tile
# ---------------------------------------------------------------------------

def get_ipo_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.ipo_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, close, days_listed
                FROM india.ipo_alerts
                WHERE as_of_date = :d
                ORDER BY days_listed ASC
                """
            ),
            {"d": selected},
        ).mappings().all()

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "rows": [dict(r) for r in rows],
    }
