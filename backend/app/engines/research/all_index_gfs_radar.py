"""One de-duplicated RSI–GFS radar across every loaded Nifty index universe.

This intentionally does not use sector leadership or relative strength as a
gate. A stock appears whenever its own confirmed Monthly → Weekly → Daily
GFS lifecycle is eligible, even when its sector is lagging.
"""
from __future__ import annotations

import threading
import time

import pandas as pd
from sqlalchemy import text

from app.db.base import engine
from app.engines.research.index_gfs_candidates import _as_history, get_positional_candidate


_CACHE: dict[str, object] | None = None
_CACHE_TTL_SECONDS = 10 * 60
_LOCK = threading.Lock()
_HISTORY_LIMIT = 1400
_ORDER = {
    "READY_BULLISH": 0,
    "READY_BEARISH": 1,
    "WATCHING_BULLISH": 2,
    "WATCHING_BEARISH": 3,
}


def _load_memberships_and_histories() -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    with engine.connect() as connection:
        membership_rows = connection.execute(
            text(
                """
                SELECT ic.symbol, ic.index_name, i.category
                FROM india.index_constituents AS ic
                LEFT JOIN india.indices AS i ON i.index_name = ic.index_name
                ORDER BY ic.symbol, ic.index_name
                """
            )
        ).mappings().all()

        if not membership_rows:
            return {}, {}

        history_rows = connection.execute(
            text(
                """
                WITH universe AS (
                    SELECT DISTINCT symbol FROM india.index_constituents
                ), ranked_history AS (
                    SELECT p.symbol, p.date, p.open, p.high, p.low, p.close, p.volume, p.deliv_pct,
                           ROW_NUMBER() OVER (PARTITION BY p.symbol ORDER BY p.date DESC) AS rank_desc
                    FROM india.prices AS p
                    JOIN universe AS u ON u.symbol = p.symbol
                )
                SELECT symbol, date, open, high, low, close, volume, deliv_pct
                FROM ranked_history
                WHERE rank_desc <= :history_limit
                ORDER BY symbol, date
                """
            ),
            {"history_limit": _HISTORY_LIMIT},
        ).mappings().all()

    memberships: dict[str, list[dict]] = {}
    for row in membership_rows:
        memberships.setdefault(str(row["symbol"]), []).append(
            {"index_name": str(row["index_name"]), "category": row["category"]}
        )

    histories: dict[str, list[dict]] = {}
    for row in history_rows:
        payload = dict(row)
        histories.setdefault(str(payload.pop("symbol")), []).append(payload)
    return memberships, histories


def _assemble_radar(memberships: dict[str, list[dict]], histories: dict[str, list[dict]]) -> dict:
    candidates: list[dict] = []
    analysed_count = 0
    data_pending_count = 0
    as_of: str | None = None

    for symbol, index_memberships in memberships.items():
        history = histories.get(symbol)
        if not history:
            continue
        frame = _as_history(history)
        if frame.empty:
            continue
        analysed_count += 1
        candidate = get_positional_candidate(symbol, frame)
        if candidate is None:
            continue
        if candidate["status"] == "DATA_PENDING":
            data_pending_count += 1
            continue
        candidate["index_memberships"] = index_memberships
        candidates.append(candidate)
        candidate_as_of = candidate["daily"]["as_of"]
        if candidate_as_of and (as_of is None or candidate_as_of > as_of):
            as_of = candidate_as_of

    candidates.sort(
        key=lambda item: (
            _ORDER.get(item["status"], 9),
            -len(item["index_memberships"]),
            item["symbol"],
        )
    )
    index_names = {
        membership["index_name"]
        for index_memberships in memberships.values()
        for membership in index_memberships
    }
    return {
        "template": "POSITIONAL_M_W_D",
        "source": "TradON confirmed daily candles; independent of sector relative strength",
        "as_of": as_of,
        "index_count": len(index_names),
        "universe_count": len(memberships),
        "analysed_count": analysed_count,
        "unavailable_count": len(memberships) - analysed_count,
        "data_pending_count": data_pending_count,
        "candidates": candidates,
    }


def get_all_index_gfs_radar() -> dict:
    """Return current RSI–GFS candidates from every loaded index membership.

    One symbol is analysed once regardless of how many indices contain it. Its
    membership tags remain visible, so the user can still filter or review it
    in its original index contexts.
    """
    global _CACHE
    now = time.time()
    if _CACHE and now - float(_CACHE["time"]) < _CACHE_TTL_SECONDS:
        return _CACHE["data"]  # type: ignore[return-value]

    with _LOCK:
        now = time.time()
        if _CACHE and now - float(_CACHE["time"]) < _CACHE_TTL_SECONDS:
            return _CACHE["data"]  # type: ignore[return-value]
        memberships, histories = _load_memberships_and_histories()
        if not memberships:
            return {"error": "No index constituents are available for the RSI–GFS radar yet."}
        data = _assemble_radar(memberships, histories)
        _CACHE = {"time": now, "data": data}
        return data
