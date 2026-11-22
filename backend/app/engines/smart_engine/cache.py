"""Read/write layer for india.verdict_cache — the Postgres cache of Smart
Engine verdicts. Recomputed once daily (app/engines/data/jobs/
recompute_verdicts.py), not on every Stock Profile page view, per the
FastAPI port plan's caching decision.

Three entry points, matching the plan's three call paths:
  - get_latest_verdict()   — cache-only read (thin /verdict endpoint)
  - get_or_compute_verdict() — cache read with on-demand-compute fallback
    (the main Stock Profile endpoint's read path)
  - compute_verdict_live() — cache-bypass, direct full_analysis() call
    (reserved for a future intraday/live path)
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Callable, Optional

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.verdict_cache import VerdictCache
from app.engines.smart_engine.full_analysis import full_analysis

# Bump whenever SmartSignalEngine's scoring logic changes, so a cached row
# can be identified as stale-by-engine-version if that's ever needed.
SMART_ENGINE_VERSION = "2.1.0-weighted-delivery-t2t"


def _json_safe(obj):
    """Recursively convert full_analysis()'s result dict into something
    JSON-serializable for JSONB storage. The analyzer classes return raw
    pandas Timestamps/dates and numpy scalar types nested throughout
    (e.g. structure.swing_highs[].date, various numpy float64 scores) —
    none of that is JSON-safe as-is."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, (pd.Timestamp, datetime, date)):
        return obj.isoformat()
    if isinstance(obj, np.generic):
        val = obj.item()
        return None if isinstance(val, float) and val != val else val
    if isinstance(obj, float) and obj != obj:  # NaN
        return None
    return obj


def get_latest_verdict(symbol: str) -> Optional[dict]:
    """Cache-only read: the most recent cached verdict row for `symbol`,
    or None on a miss. Does not compute anything."""
    with engine.connect() as con:
        row = con.execute(
            text("""
                SELECT symbol, as_of_date, computed_at, engine_version,
                       signal, signal_type, score, max_score, confidence,
                       confidence_band, full_result
                FROM india.verdict_cache
                WHERE symbol = :symbol
                ORDER BY as_of_date DESC
                LIMIT 1
            """),
            {"symbol": symbol},
        ).mappings().first()
    return dict(row) if row and row["engine_version"] == SMART_ENGINE_VERSION else None


def upsert_verdict(symbol: str, result: dict, as_of_date: date = None) -> None:
    """Write one verdict row. Upserts on (symbol, as_of_date) so a same-day
    rerun (e.g. re-running the recompute job, or an on-demand cache-miss
    compute) overwrites rather than errors or duplicates."""
    as_of_date = as_of_date or date.today()
    safe_result = _json_safe(result)
    stmt = pg_insert(VerdictCache).values(
        symbol=symbol,
        as_of_date=as_of_date,
        computed_at=datetime.now(timezone.utc),
        engine_version=SMART_ENGINE_VERSION,
        signal=result.get("signal"),
        signal_type=result.get("signal_type"),
        score=_json_safe(result.get("score")),
        max_score=_json_safe(result.get("max_score")),
        confidence=_json_safe(result.get("confidence")),
        confidence_band=result.get("confidence_band"),
        full_result=safe_result,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "signal": stmt.excluded.signal,
            "signal_type": stmt.excluded.signal_type,
            "score": stmt.excluded.score,
            "max_score": stmt.excluded.max_score,
            "confidence": stmt.excluded.confidence,
            "confidence_band": stmt.excluded.confidence_band,
            "full_result": stmt.excluded.full_result,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def compute_verdict_live(symbol: str, df: pd.DataFrame, config: dict = None) -> dict:
    """Cache-bypass path: calls full_analysis() directly, no DB read/write.
    Not wired to any endpoint yet — reserved for a future intraday/live
    path so the caching layer above never needs to change to add it."""
    return full_analysis(symbol, df=df, config=config)


def get_or_compute_verdict(symbol: str, load_price_history: Callable[[str], pd.DataFrame]) -> dict:
    """Stock Profile's read path: cache hit -> return the cached
    full_result. Cache miss (new listing, job gap, job failure) -> compute
    synchronously via full_analysis(), write it back so the next request is
    a hit, then return it. `load_price_history(symbol)` is injected so this
    module doesn't need to know how the caller sources price history.
    """
    cached = get_latest_verdict(symbol)
    if cached is not None:
        return cached["full_result"]

    df = load_price_history(symbol)
    result = full_analysis(symbol, df=df)
    if "error" not in result:
        upsert_verdict(symbol, result, as_of_date=pd.Timestamp(df["DATE"].iloc[-1]).date())
    return result
