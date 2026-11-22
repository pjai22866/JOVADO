"""Batch job: price/RSI/sector/OBV/delivery-state/seasonality context
for every symbol matched by >=1 of the 21 Scan Hub scanners today,
upserted into india.scan_hub_symbol_context. Feeds the Scan Hub "All
Matches" table's Price/%Chg/Sector/RSI/OBV/Deliv/Season columns.

Price/%Chg/RSI (2026-09-03): compute_symbol_snapshot() already returns
ltp/chg_pct/rsi -- the original build only captured the OBV/Deliv/
Season fields from that same call and discarded these three, even
though they cost nothing extra (same price_rows already loaded). Price
is the EOD close from india.prices, not a live intraday quote --
confirmed with Jaimin: consistent with every other once-daily
precomputed number on this page rather than a new live-fetch path.

Sector is bulk-loaded from india.sectors, same table + "bulk load, not
per-symbol" pattern get_index_constituents() already uses -- covers
~84% of a typical matched-symbol set (checked live), same "Unknown"-
style gap all_index.py already documents for this table; null for the
rest, not a new case to invent.

Meant to run as the LAST step of daily_pipeline.py, after all 20
scanners have written their day's results -- it needs to know the
current matched-symbol set (via scan_hub_matches.get_latest_matched_symbols())
before it can compute anything. Standalone entry point for manual runs:

    backend/.venv/bin/python -m app.engines.data.jobs.compute_scan_hub_context

Reuses compute_symbol_snapshot() (all_index.py) -- same non-composite
OBV-trend/delivery-state logic already used by Indices' constituent
tables and symbol_heat, not a second implementation. That function's
own scope was previously only ever invoked against the 764 index-
constituent symbols; investigation found just ~34% overlap with a
typical day's scanner-matched symbol set, so this job extends its
reach to the full matched set (typically ~1-2k symbols) rather than
leaving two-thirds of All Matches rows without OBV/Deliv/Season data.

Bulk-fetches each matched symbol's trailing 260 price rows in ONE query
(a ROW_NUMBER()-per-symbol window, capped at 260, ordered DESC) instead
of one query per symbol -- ~1-2k individual round trips would be far
too slow for a batch step; same "one bulk query, not per-symbol" pattern
sector_heatmap.py and get_index_constituents() already use. Seasonality
(current calendar month's avg return / win rate from india.monthly_returns)
is bulk-fetched the same way, mirroring get_index_constituents()'s own
inline computation exactly (not smart_engine's _check_seasonality,
which only returns a pass/fail label, not the raw numbers this needs).
"""
from __future__ import annotations

import itertools
import logging
import time
from datetime import datetime

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.scan_hub_symbol_context import ScanHubSymbolContext
from app.engines.research.all_index import compute_symbol_snapshot
from app.engines.research.scan_hub_matches import get_latest_matched_symbols

logger = logging.getLogger(__name__)


def _bulk_load_price_rows(symbols: list[str]) -> dict[str, list[tuple]]:
    """One query, trailing <=260 rows per symbol, DESC by date -- same
    shape compute_symbol_snapshot() expects (date, close, high, low,
    volume, deliv_pct, deliv_qty), symbol column dropped before returning."""
    if not symbols:
        return {}
    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, date, close, high, low, volume, deliv_pct, deliv_qty, series
                FROM (
                    SELECT symbol, date, close, high, low, volume, deliv_pct, deliv_qty, series,
                           ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date DESC) AS rn
                    FROM india.prices
                    WHERE symbol = ANY(:symbols)
                ) t
                WHERE rn <= 260
                ORDER BY symbol, rn
                """
            ),
            {"symbols": symbols},
        ).fetchall()
    return {
        sym: [tuple(r)[1:] for r in group]
        for sym, group in itertools.groupby(rows, key=lambda r: r[0])
    }


def _bulk_load_sectors(symbols: list[str]) -> dict[str, str | None]:
    """One query for the whole matched-symbol set -- same bulk pattern
    get_index_constituents() already uses for this exact table."""
    if not symbols:
        return {}
    with engine.connect() as con:
        rows = con.execute(
            text("SELECT symbol, sector FROM india.sectors WHERE symbol = ANY(:symbols)"),
            {"symbols": symbols},
        ).fetchall()
    return {sym: sector for sym, sector in rows}


def _bulk_load_seasonality(symbols: list[str]) -> dict[str, dict]:
    """Current-month ret_pct rows for every matched symbol in one query
    -- same computation as get_index_constituents()'s inline block."""
    if not symbols:
        return {}
    cur_month = datetime.now().month
    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, ret_pct FROM india.monthly_returns
                WHERE symbol = ANY(:symbols) AND month = :m AND ret_pct IS NOT NULL
                  AND (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)
                """
            ),
            {"symbols": symbols, "m": cur_month},
        ).fetchall()
    out: dict[str, list[float]] = {}
    for sym, ret in rows:
        out.setdefault(sym, []).append(float(ret))

    result = {}
    for sym, vals in out.items():
        result[sym] = {
            "seasonality_return": round(sum(vals) / len(vals), 2),
            "seasonality_win_rate": round(sum(1 for v in vals if v > 0) / len(vals) * 100, 1),
            "seasonality_years": len(vals),
        }
    return result


def compute_scan_hub_context() -> dict:
    """Same per-symbol logic as get_index_constituents()'s row assembly
    (compute_symbol_snapshot + inline seasonality), applied to the full
    scanner-matched symbol set instead of one index's constituent list."""
    as_of_date, symbols = get_latest_matched_symbols()
    symbol_list = sorted(symbols)

    price_rows_by_symbol = _bulk_load_price_rows(symbol_list)
    seasonality_by_symbol = _bulk_load_seasonality(symbol_list)
    sector_by_symbol = _bulk_load_sectors(symbol_list)

    alerts = []
    for sym in symbol_list:
        price_rows = price_rows_by_symbol.get(sym)
        if not price_rows:
            continue
        snapshot = compute_symbol_snapshot(price_rows)
        if snapshot is None:
            continue
        seas = seasonality_by_symbol.get(
            sym, {"seasonality_return": None, "seasonality_win_rate": None, "seasonality_years": 0}
        )
        alerts.append(
            {
                "symbol": sym,
                # Row date is the actual latest candle consumed, not the day
                # a catch-up/weekend job happened to run.
                "data_as_of": price_rows[0][0],
                "ltp": snapshot["ltp"],
                "chg_pct": snapshot["chg_pct"],
                "rsi": snapshot["rsi"],
                "sector": sector_by_symbol.get(sym),
                "obv_trend": snapshot["obv_trend"],
                "divergence": snapshot["divergence"],
                "deliv_pct": snapshot["deliv_pct"],
                "deliv_avg_20d": snapshot["deliv_avg_20d"],
                "deliv_state": snapshot["deliv_state"],
                **seas,
            }
        )
    return {"as_of_date": as_of_date, "matched_symbols": len(symbol_list), "alerts": alerts}


def upsert_scan_hub_context(alert: dict) -> None:
    stmt = pg_insert(ScanHubSymbolContext).values(
        symbol=alert["symbol"],
        date=alert["data_as_of"],
        ltp=alert["ltp"],
        chg_pct=alert["chg_pct"],
        rsi=alert["rsi"],
        sector=alert["sector"],
        obv_trend=alert["obv_trend"],
        divergence=alert["divergence"],
        deliv_pct=alert["deliv_pct"],
        deliv_avg_20d=alert["deliv_avg_20d"],
        deliv_state=alert["deliv_state"],
        seasonality_return=alert["seasonality_return"],
        seasonality_win_rate=alert["seasonality_win_rate"],
        seasonality_years=alert["seasonality_years"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol"],
        set_={
            "date": stmt.excluded.date,
            "ltp": stmt.excluded.ltp,
            "chg_pct": stmt.excluded.chg_pct,
            "rsi": stmt.excluded.rsi,
            "sector": stmt.excluded.sector,
            "obv_trend": stmt.excluded.obv_trend,
            "divergence": stmt.excluded.divergence,
            "deliv_pct": stmt.excluded.deliv_pct,
            "deliv_avg_20d": stmt.excluded.deliv_avg_20d,
            "deliv_state": stmt.excluded.deliv_state,
            "seasonality_return": stmt.excluded.seasonality_return,
            "seasonality_win_rate": stmt.excluded.seasonality_win_rate,
            "seasonality_years": stmt.excluded.seasonality_years,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_scan_hub_context_computation() -> dict:
    t0 = time.time()
    result = compute_scan_hub_context()
    ok, failed = 0, 0

    for alert in result["alerts"]:
        try:
            upsert_scan_hub_context(alert)
            ok += 1
        except Exception:
            logger.exception("scan hub context upsert failed for %s", alert.get("symbol"))
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {
        "as_of_date": result["as_of_date"],
        "matched_symbols": result["matched_symbols"],
        "ok": ok,
        "failed": failed,
        "elapsed_sec": elapsed,
    }
    logger.info("scan hub context computation complete: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_scan_hub_context_computation())
