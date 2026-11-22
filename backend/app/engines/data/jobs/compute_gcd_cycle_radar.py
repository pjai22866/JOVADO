"""Persist the after-market GCD Cycle Radar research queue.

The UI only reads this completed daily batch.  It never scans thousands of
stocks synchronously when the user opens the page, and it never hides a
coverage gap: stale, short-history, no-window and processing-error counts are
stored on the companion run row.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import delete, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.gcd_cycle_radar import GcdCycleRadarCandidate, GcdCycleRadarRun
from app.engines.research.gcd_cycle import _cached_index_series, build_gcd_cycle_radar_candidates

logger = logging.getLogger(__name__)

HISTORY_LIMIT = 2_600
BATCH_SIZE = 80
RADAR_HORIZON_DAYS = 366


def _chunks(values: list[str], size: int) -> Iterator[list[str]]:
    for start in range(0, len(values), size):
        yield values[start : start + size]


def _universe() -> tuple[date | None, list[str]]:
    with engine.connect() as connection:
        latest = connection.execute(text("SELECT MAX(date) FROM india.prices")).scalar()
        symbols = [str(row[0]) for row in connection.execute(text("SELECT DISTINCT symbol FROM india.prices ORDER BY symbol")).all()]
    return latest, symbols


def _histories(
    symbols: list[str],
) -> tuple[dict[str, pd.DataFrame], dict[str, str | None], dict[str, str | None]]:
    if not symbols:
        return {}, {}, {}
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT symbol, date, open, high, low, close, volume, deliv_pct, deliv_qty, series
                FROM (
                    SELECT p.symbol, p.date, p.open, p.high, p.low, p.close, p.volume, p.deliv_pct, p.deliv_qty, p.series,
                           ROW_NUMBER() OVER (PARTITION BY p.symbol ORDER BY p.date DESC) AS rank_desc
                    FROM india.prices p
                    WHERE p.symbol = ANY(:symbols)
                ) recent
                WHERE rank_desc <= :history_limit
                ORDER BY symbol, date
                """
            ),
            {"symbols": symbols, "history_limit": HISTORY_LIMIT},
        ).mappings().all()
        sector_rows = connection.execute(
            text("SELECT symbol, sector, industry FROM india.sectors WHERE symbol = ANY(:symbols)"),
            {"symbols": symbols},
        ).mappings().all()

    by_symbol: dict[str, list[dict]] = {}
    for row in rows:
        by_symbol.setdefault(str(row["symbol"]), []).append(dict(row))
    frames: dict[str, pd.DataFrame] = {}
    for symbol, values in by_symbol.items():
        frame = pd.DataFrame(values).rename(columns={"date": "DATE"})
        frame["DATE"] = pd.to_datetime(frame["DATE"], errors="coerce")
        for column in ("open", "high", "low", "close", "volume", "deliv_pct"):
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        frames[symbol] = frame.dropna(subset=["DATE", "open", "high", "low", "close"]).reset_index(drop=True)
    return (
        frames,
        {str(row["symbol"]): row["sector"] for row in sector_rows},
        {str(row["symbol"]): row["industry"] for row in sector_rows},
    )


def _payload_with_identity(candidate: dict, sector: str | None, industry: str | None) -> dict:
    """Keep the source classification beside a completed Radar observation.

    Sector and industry remain owned by ``india.sectors``.  The values here are
    a read-only snapshot so a completed Radar batch can always explain the
    theme that was present when the batch ran.
    """
    return {**candidate, "sector": sector, "industry": industry}


def run_gcd_cycle_radar_computation(*, horizon_days: int = RADAR_HORIZON_DAYS) -> dict:
    """Compute and atomically persist one all-stored-symbol GCD Radar run."""
    # Official index history may have been refreshed immediately before this
    # job. Clear the lightweight in-process cache so every completed Radar
    # batch uses the same fresh benchmark data as the current price batch.
    # Older desktop processes cached this helper; newer ones deliberately
    # read the just-refreshed local master every time. Support both without
    # making a completed Radar batch fail during a rolling upgrade.
    clear_cache = getattr(_cached_index_series, "cache_clear", None)
    if callable(clear_cache):
        clear_cache()
    started = time.monotonic()
    as_of_date, symbols = _universe()
    if as_of_date is None:
        return {"status": "WAITING_FOR_DATA", "reason": "No stored daily price candles are available yet."}

    counts = {
        "universe_count": len(symbols),
        "analysed_count": 0,
        "candidate_count": 0,
        "ready_count": 0,
        "watching_count": 0,
        "cycle_only_count": 0,
        "insufficient_history_count": 0,
        "stale_data_count": 0,
        "no_window_count": 0,
        "processing_error_count": 0,
    }
    candidates: list[dict] = []

    for batch in _chunks(symbols, BATCH_SIZE):
        histories, sectors, industries = _histories(batch)
        for symbol in batch:
            history = histories.get(symbol)
            if history is None or len(history) < 260:
                counts["insufficient_history_count"] += 1
                continue
            latest = history.iloc[-1]["DATE"].date()
            if latest != as_of_date:
                counts["stale_data_count"] += 1
                continue
            counts["analysed_count"] += 1
            try:
                symbol_candidates = build_gcd_cycle_radar_candidates(symbol, history, horizon_days=horizon_days)
            except Exception:
                logger.exception("GCD radar: unable to evaluate %s", symbol)
                counts["processing_error_count"] += 1
                continue
            if not symbol_candidates:
                counts["no_window_count"] += 1
                continue
            selected_candidates = [
                _payload_with_identity(candidate, sectors.get(symbol), industries.get(symbol))
                for candidate in symbol_candidates
            ]
            candidates.append({"symbol": symbol, "candidates": selected_candidates})
            counts["candidate_count"] += len(selected_candidates)
            for candidate in selected_candidates:
                if candidate["stage"] == "READY_FOR_REVIEW":
                    counts["ready_count"] += 1
                elif candidate["stage"] == "WATCH_CLOSELY":
                    counts["watching_count"] += 1
                else:
                    counts["cycle_only_count"] += 1

    issue = None
    if counts["processing_error_count"]:
        issue = f"{counts['processing_error_count']} symbol(s) could not be evaluated; the count remains visible instead of being silently omitted."
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        connection.execute(delete(GcdCycleRadarCandidate).where(GcdCycleRadarCandidate.as_of_date == as_of_date))
        if candidates:
            connection.execute(
                pg_insert(GcdCycleRadarCandidate),
                [
                    {
                        "as_of_date": as_of_date,
                        "symbol": item["symbol"],
                        "stage": min(item["candidates"], key=lambda candidate: (candidate["cycle"]["days_to_window"], -candidate["priority"]))["stage"],
                        "days_to_window": min(candidate["cycle"]["days_to_window"] for candidate in item["candidates"]),
                        "priority": max(candidate["priority"] for candidate in item["candidates"]),
                        "payload": item,
                    }
                    for item in candidates
                ],
            )
        run_values = {"as_of_date": as_of_date, **counts, "issue": issue, "completed_at": now}
        statement = pg_insert(GcdCycleRadarRun).values(**run_values)
        connection.execute(
            statement.on_conflict_do_update(
                index_elements=["as_of_date"],
                set_={key: statement.excluded[key] for key in run_values if key != "as_of_date"},
            )
        )

    elapsed = round(time.monotonic() - started, 1)
    summary = {"status": "READY", "as_of_date": as_of_date.isoformat(), **counts, "elapsed_sec": elapsed, "issue": issue}
    logger.info("GCD Cycle Radar computation complete: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_gcd_cycle_radar_computation())
