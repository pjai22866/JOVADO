from functools import lru_cache
from typing import Literal

from fastapi import APIRouter

from app.engines.research.symbols import search_indices, search_symbols
from app.engines.data.upstox.instruments import fetch_nse_equity_instruments

router = APIRouter(prefix="/api/research/symbols", tags=["symbols"])


@lru_cache(maxsize=1)
def _upstox_symbols() -> tuple[str, ...]:
    return tuple(sorted(fetch_nse_equity_instruments()))


def _stock_results(q: str, limit: int = 15) -> list[dict]:
    prefix = q.strip().upper()
    if not prefix:
        return []

    try:
        local_results = search_symbols(prefix, limit=limit)
    except Exception:
        local_results = []

    # A fresh JOVADO database can be healthy while its NSE catalogue is
    # still empty or incomplete. Fill the remaining suggestions from the
    # Upstox instrument master instead of treating an empty SQL result as
    # the final answer.
    merged = list(local_results)
    seen = {result["symbol"] for result in merged}
    if len(merged) >= limit:
        return merged[:limit]

    try:
        upstox_symbols = _upstox_symbols()
    except Exception:
        return merged[:limit]

    for symbol in upstox_symbols:
        if symbol.startswith(prefix) and symbol not in seen:
            merged.append({"symbol": symbol, "name": "NSE equity · Upstox"})
            seen.add(symbol)
            if len(merged) >= limit:
                break
    return merged


@router.get("")
def symbols(q: str = "", scope: Literal["stock", "index", "all"] = "stock"):
    # scope defaults to "stock" -- byte-identical to the old stock-only
    # endpoint for every existing caller (Stock Profile's SymbolSearch
    # usage passes no scope at all). "all" caps indices to 5 and stocks
    # to 10 rather than a flat combined limit, so a broad query (e.g.
    # "N") that matches a lot of stocks can't crowd every index result
    # out of the dropdown entirely.
    if scope == "stock":
        return {"results": [{"type": "stock", **r} for r in _stock_results(q)]}
    if scope == "index":
        return {"results": [{"type": "index", **r} for r in search_indices(q)]}
    stocks = [{"type": "stock", **r} for r in _stock_results(q, limit=10)]
    indices = [{"type": "index", **r} for r in search_indices(q, limit=5)]
    return {"results": stocks + indices}
