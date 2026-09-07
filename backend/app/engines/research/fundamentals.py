"""Fundamentals engine logic: market cap, P/E, P/B, dividend yield, beta —
ported from the Streamlit project's stock_overview.py::get_basic_info().
Live yfinance `.info` call, class-level 30-min TTL cache matching the
pattern already used by MarketRegimeDetector / RelativeStrengthEngine
(not the old code's unbounded lru_cache — this codebase caches on a TTL
so a corporate action or re-rating shows up within the session)."""
from __future__ import annotations

from datetime import datetime

import yfinance as yf

_CACHE: dict[str, dict] = {}
_TTL_SECONDS = 1800


def _format_market_cap(mcap: float) -> str:
    if mcap >= 1e12:
        return f"₹{mcap / 1e12:.2f} Lakh Cr"
    if mcap >= 1e10:
        return f"₹{mcap / 1e10:.2f} K Cr"
    if mcap >= 1e7:
        return f"₹{mcap / 1e7:.2f} Cr"
    return f"₹{mcap:,.0f}"


def get_fundamentals(symbol: str) -> dict:
    """market_cap / market_cap_str / pe_ratio / pb_ratio / dividend_yield /
    beta for `symbol`, or all-None fields if yfinance has nothing (e.g. a
    newly-listed or thinly-covered company) — never raises."""
    cached = _CACHE.get(symbol)
    if cached and (datetime.now() - cached["time"]).total_seconds() < _TTL_SECONDS:
        return cached["data"]

    result = {
        "market_cap": None,
        "market_cap_str": None,
        "pe_ratio": None,
        "pb_ratio": None,
        "dividend_yield": None,
        "beta": None,
    }
    try:
        info = yf.Ticker(f"{symbol}.NS").info
        if info and len(info) >= 5:
            mcap = info.get("marketCap") or 0
            result["market_cap"] = mcap or None
            result["market_cap_str"] = _format_market_cap(mcap) if mcap else None
            result["pe_ratio"] = info.get("trailingPE")
            result["pb_ratio"] = info.get("priceToBook")
            result["dividend_yield"] = info.get("dividendYield")
            result["beta"] = info.get("beta")
    except Exception:
        pass

    _CACHE[symbol] = {"data": result, "time": datetime.now()}
    return result
