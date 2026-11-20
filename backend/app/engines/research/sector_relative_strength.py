"""On-demand sector index relative-strength comparison versus Nifty 50."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from sqlalchemy import text

from app.db.base import engine
from app.engines.research.nifty_official_history import get_official_close_history

_CACHE: dict[tuple[int, tuple[str, ...]], dict] = {}
_LOCK = threading.Lock()
_TTL_SECONDS = 20 * 60
_ALLOWED_WINDOWS = {5, 10, 15, 20, 60, 120}


def _history(index_name: str, _ticker: str, days: int) -> pd.Series:
    # Every visible sector gets the same official Nifty Indices history
    # first. This prevents a daily change being mislabelled as multi-day data.
    official = get_official_close_history(index_name, days)
    if len(official) >= days + 1:
        return official.tail(days + 1)
    # Do not substitute an uneven third-party series here.  A comparison is
    # only meaningful when both the index and Nifty 50 use the same official
    # completed-close source; an empty series is surfaced as unavailable.
    return pd.Series(dtype=float)


def _streak(relative_daily: pd.Series) -> int:
    streak = 0
    for value in reversed(relative_daily.tolist()):
        if value > 0:
            streak += 1
        else:
            break
    return streak


def get_index_relative_strength(days: int, categories: tuple[str, ...] | None = None) -> dict:
    """Compare every requested Nifty index group against Nifty 50.

    Categories are kept separate for interpretation, but every index is
    calculated from the identical completed-close method.  This prevents a
    thematic or broad index from silently disappearing merely because it is
    not labelled ``Sector`` in JOVADO's catalogue.
    """
    if days not in _ALLOWED_WINDOWS:
        return {"error": "days must be one of 5, 10, 15, 20, 60 or 120"}
    requested = tuple(sorted(categories or ("Broad", "Sector", "Thematic", "Strategy")))
    cache_key = (days, requested)
    cached = _CACHE.get(cache_key)
    now = time.time()
    if cached and now - cached["time"] < _TTL_SECONDS:
        return cached["data"]

    with _LOCK:
        cached = _CACHE.get(cache_key)
        if cached and time.time() - cached["time"] < _TTL_SECONDS:
            return cached["data"]
        with engine.connect() as con:
            indices = con.execute(text(
                "SELECT index_name, category, ticker FROM india.indices "
                "WHERE category = ANY(:categories) ORDER BY category, index_name"
            ), {"categories": list(requested)}).fetchall()
            nifty_ticker = con.execute(text("SELECT ticker FROM india.indices WHERE index_name='Nifty 50'")).scalar()
        if not nifty_ticker:
            return {"error": "Nifty 50 benchmark ticker is unavailable"}
        benchmark = _history("Nifty 50", nifty_ticker, days)

        def row(item: tuple[str, str, str | None]) -> dict:
            name, category, ticker = item
            try:
                closes = _history(name, ticker or "", days)
                joined = pd.concat({"sector": closes, "nifty": benchmark}, axis=1, join="inner").dropna().tail(days + 1)
                if (len(joined) != days + 1 or joined.index[-1] != benchmark.index[-1]
                    or not joined.index.equals(benchmark.index)):
                    return {
                        "index_name": name, "category": category, "days": 0,
                        "index_return_pct": None, "nifty_return_pct": None,
                        "outperformance_pct": None, "outperform_days": 0,
                        "outperform_streak_days": 0, "history_status": "unavailable",
                    }
                sector_return = (joined["sector"].iloc[-1] / joined["sector"].iloc[0] - 1) * 100
                nifty_return = (joined["nifty"].iloc[-1] / joined["nifty"].iloc[0] - 1) * 100
                relative_daily = joined["sector"].pct_change().dropna() - joined["nifty"].pct_change().dropna()
                return {
                    "index_name": name,
                    "category": category,
                    "days": len(joined) - 1,
                    "as_of_date": str(joined.index[-1].date()),
                    "index_return_pct": round(float(sector_return), 2),
                    "nifty_return_pct": round(float(nifty_return), 2),
                    "outperformance_pct": round(float(sector_return - nifty_return), 2),
                    "outperform_days": int((relative_daily > 0).sum()),
                    "outperform_streak_days": _streak(relative_daily),
                    "history_status": "available",
                }
            except Exception:
                return {
                    "index_name": name, "category": category, "days": 0,
                    "index_return_pct": None, "nifty_return_pct": None,
                    "outperformance_pct": None, "outperform_days": 0,
                    "outperform_streak_days": 0, "history_status": "unavailable",
                }

        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(row, indices))
        rows.sort(key=lambda item: (item["history_status"] == "available", item["outperformance_pct"] if item["outperformance_pct"] is not None else float("-inf")), reverse=True)
        data = {"window_days": days, "source": "official Nifty index close history", "indices": rows}
        _CACHE[cache_key] = {"data": data, "time": time.time()}
        return data


def get_sector_relative_strength(days: int) -> dict:
    """Compatibility response for the original sector-only radar."""
    result = get_index_relative_strength(days, ("Sector",))
    if "error" in result:
        return result
    return {
        "window_days": result["window_days"],
        "source": result["source"],
        "unavailable_count": sum(row["history_status"] != "available" for row in result["indices"]),
        "sectors": [
            {
                **row,
                "sector_return_pct": row["index_return_pct"],
            }
            for row in result["indices"]
            if row["history_status"] == "available"
        ],
    }
