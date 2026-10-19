"""Refresh JOVADO's complete official Nifty benchmark history.

Live index quotes are enough for an intraday tile, but GCD's market/sector
context needs a completed-close history for its 20/50-day structure read.
This job seeds and refreshes the same ``india.index_value_history`` table for
every locally supported Nifty index using the official Nifty Indices report.
It is intentionally separate from the screen request path: opening GCD never
waits on external downloads or receives a substituted benchmark.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlalchemy import text

from app.db.base import engine
from app.engines.research.nifty_official_history import _OFFICIAL_NAME, get_official_close_history

logger = logging.getLogger(__name__)

# 50 closes are required by GCD's MA50 regime. Requesting 60 gives the
# downloader a small completed-session buffer while it stores the full
# official report (up to the preceding 360 calendar days) locally.
REGIME_HISTORY_SESSIONS = 50
REFRESH_REQUIRED_SESSIONS = 60
MAX_REFRESH_WORKERS = 4


def _eligible_index_names() -> list[str]:
    """Return only JOVADO's seeded, official Nifty index labels.

    The prefix check mirrors the seeded Streamlit catalogue (``Nifty Bank``,
    ``Nifty IT``, etc.).  It includes every real Nifty index without relying
    on an internal short label such as ``Bank`` and excludes the synthetic
    ``F&O Stocks`` watchlist.
    """
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT index_name FROM india.indices ORDER BY index_name")
        ).scalars().all()
    return [
        str(name)
        for name in rows
        if str(name) in _OFFICIAL_NAME or str(name).casefold().startswith("nifty ")
    ]


def _refresh_one(index_name: str, required_sessions: int) -> dict:
    series = get_official_close_history(index_name, required_sessions)
    closes = int(len(series))
    if closes >= REGIME_HISTORY_SESSIONS:
        return {
            "index_name": index_name,
            "status": "READY",
            "completed_closes": closes,
            "data_as_of": series.index[-1].date().isoformat(),
        }
    return {
        "index_name": index_name,
        "status": "INCOMPLETE",
        "completed_closes": closes,
        "data_as_of": series.index[-1].date().isoformat() if closes else None,
    }


def refresh_official_index_history(
    index_names: list[str] | None = None,
    *,
    required_sessions: int = REFRESH_REQUIRED_SESSIONS,
    max_workers: int = MAX_REFRESH_WORKERS,
) -> dict:
    """Refresh all supported official Nifty index histories and summarize it.

    Failures are isolated per index so one delayed official report never
    blocks the GCD Radar or the rest of the after-market refresh.
    ``index_names`` exists for a focused repair and deterministic tests.
    """
    try:
        names = sorted(set(index_names if index_names is not None else _eligible_index_names()))
    except Exception as exc:
        logger.exception("official index history: could not read the local index catalogue")
        return {
            "status": "UNAVAILABLE",
            "reason": f"The local index catalogue could not be reached: {type(exc).__name__}: {exc}",
            "requested": 0,
            "ready": 0,
            "incomplete": 0,
            "failed": 0,
            "indices": [],
        }
    if not names:
        return {
            "status": "SKIPPED",
            "reason": "No locally seeded official Nifty indices are available for refresh.",
            "requested": 0,
            "ready": 0,
            "incomplete": 0,
            "failed": 0,
            "indices": [],
        }

    workers = max(1, min(max_workers, len(names)))
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="nifty-history") as pool:
        futures = {pool.submit(_refresh_one, name, required_sessions): name for name in names}
        for future in as_completed(futures):
            name = futures[future]
            try:
                results.append(future.result())
            except Exception as exc:  # Defensive: the downloader itself is failure-safe.
                logger.exception("official index history: refresh crashed for %s", name)
                results.append({"index_name": name, "status": "FAILED", "completed_closes": 0, "data_as_of": None, "reason": str(exc)})

    results.sort(key=lambda row: row["index_name"])
    ready = sum(row["status"] == "READY" for row in results)
    incomplete = sum(row["status"] == "INCOMPLETE" for row in results)
    failed = sum(row["status"] == "FAILED" for row in results)
    return {
        "status": "READY" if ready else "PARTIAL",
        "requested": len(names),
        "ready": ready,
        "incomplete": incomplete,
        "failed": failed,
        "required_completed_closes": REGIME_HISTORY_SESSIONS,
        "indices": results,
    }
