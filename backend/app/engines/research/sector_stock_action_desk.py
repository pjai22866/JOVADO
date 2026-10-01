"""Transparent sector-to-stock evidence desk for the Indices universe.

It intentionally keeps the user-visible evidence separate instead of turning
relative strength, flow and GFS context into one opaque score.  This is a
review queue, not a buy/sell instruction.
"""
from __future__ import annotations

import threading
import time

from app.engines.research.all_index import get_index_constituents
from app.engines.research.index_gfs_candidates import get_index_gfs_candidates
from app.engines.research.index_relative_strength import get_index_stock_relative_strength
from app.engines.research.sector_relative_strength import get_sector_relative_strength

_ALLOWED_WINDOWS = {5, 10, 15, 20}
_CACHE: dict[int, dict] = {}
_LOCK = threading.Lock()
_TTL_SECONDS = 10 * 60


def _gfs_by_symbol(index_name: str) -> dict[str, dict]:
    result = get_index_gfs_candidates(index_name)
    if "error" in result:
        return {}
    return {item["symbol"]: item for item in result.get("candidates", [])}


def _stock_evidence(index_name: str) -> dict[str, dict]:
    result = get_index_constituents(index_name)
    if "error" in result:
        return {}
    return {item["symbol"]: item for item in result.get("stocks", [])}


def _action(side: str, gfs_status: str | None) -> str:
    if side == "BULLISH" and gfs_status in {"READY_BULLISH", "WATCHING_BULLISH"}:
        return "Review GFS pullback context"
    if side == "BEARISH" and gfs_status in {"READY_BEARISH", "WATCHING_BEARISH"}:
        return "Review bearish GFS context"
    return "Open stock structure before any decision"


def get_sector_stock_action_desk(days: int = 20) -> dict:
    if days not in _ALLOWED_WINDOWS:
        return {"error": "days must be one of 5, 10, 15 or 20"}
    cached = _CACHE.get(days)
    now = time.time()
    if cached and now - cached["time"] < _TTL_SECONDS:
        return cached["data"]

    with _LOCK:
        cached = _CACHE.get(days)
        if cached and time.time() - cached["time"] < _TTL_SECONDS:
            return cached["data"]
        sectors_response = get_sector_relative_strength(days)
        if "error" in sectors_response:
            return sectors_response

        ranked = sorted(
            sectors_response.get("sectors", []),
            key=lambda item: item["outperformance_pct"],
            reverse=True,
        )
        bullish_sectors = [item for item in ranked if item["outperformance_pct"] > 0][:5]
        bearish_sectors = [item for item in reversed(ranked) if item["outperformance_pct"] < 0][:5]
        rows: list[dict] = []
        unavailable_sectors: list[str] = []

        for side, sectors in (("BULLISH", bullish_sectors), ("BEARISH", bearish_sectors)):
            for sector in sectors:
                index_name = sector["index_name"]
                relative = get_index_stock_relative_strength(index_name, days)
                if "error" in relative:
                    unavailable_sectors.append(index_name)
                    continue
                evidence_by_symbol = _stock_evidence(index_name)
                gfs_by_symbol = _gfs_by_symbol(index_name)
                candidates = list(relative.get("stocks", []))
                ordered = candidates[:5] if side == "BULLISH" else list(reversed(candidates))[:5]
                for stock in ordered:
                    symbol = stock["symbol"]
                    evidence = evidence_by_symbol.get(symbol, {})
                    gfs = gfs_by_symbol.get(symbol)
                    gfs_status = gfs.get("status") if gfs else None
                    rows.append(
                        {
                            "side": side,
                            "sector": index_name,
                            "sector_outperformance_pct": sector["outperformance_pct"],
                            "symbol": symbol,
                            "stock_return_pct": stock["stock_return_pct"],
                            "vs_nifty_pct": stock["vs_nifty_pct"],
                            "vs_sector_pct": stock["vs_sector_pct"],
                            "nifty_outperform_streak_days": stock["nifty_outperform_streak_days"],
                            "sector_outperform_streak_days": stock["sector_outperform_streak_days"],
                            "rsi": evidence.get("rsi"),
                            "obv_trend": evidence.get("obv_trend", "-"),
                            "delivery_state": evidence.get("deliv_state", "-"),
                            "divergence": evidence.get("divergence", "NONE"),
                            "gfs_status": gfs_status,
                            "gfs_reason": gfs.get("reason") if gfs else None,
                            "next_review": _action(side, gfs_status),
                        }
                    )

        result = {
            "days": days,
            "source": "confirmed stock closes compared with sector and Nifty 50, plus local OBV/delivery/GFS context",
            "bullish_sector_count": len(bullish_sectors),
            "bearish_sector_count": len(bearish_sectors),
            "unavailable_sectors": unavailable_sectors,
            "rows": rows,
        }
        _CACHE[days] = {"data": result, "time": now}
        return result
