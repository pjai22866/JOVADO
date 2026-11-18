"""Batch GFS RSI-band reads for one local Nifty index constituent universe."""
from __future__ import annotations

import time

import pandas as pd
from sqlalchemy import text

from app.db.base import engine
from app.engines.research.gfs_rsi_band import analyze_rsi_band, positional_read
from app.engines.research.stock_profile import resample_ohlcv, sanitize_imported_price_history


_CACHE: dict[str, dict] = {}
_TTL_SEC = 300


def _as_history(rows: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    return sanitize_imported_price_history(frame.rename(columns={"date": "DATE"}))


def get_positional_candidate(symbol: str, frame: pd.DataFrame) -> dict | None:
    daily = analyze_rsi_band(frame, "1d")
    weekly = analyze_rsi_band(resample_ohlcv(frame, "W-FRI"), "1w")
    monthly = analyze_rsi_band(resample_ohlcv(frame, "ME"), "1m")
    setup = positional_read(monthly, weekly, daily)
    if setup["status"] == "NO_SETUP":
        return None
    return {
        "symbol": symbol,
        "status": setup["status"],
        "reason": setup["reason"],
        "monthly": monthly.payload(),
        "weekly": weekly.payload(),
        "daily": daily.payload(),
    }


def get_index_gfs_candidates(index_name: str) -> dict:
    """Return only eligible/pending M->W->D reads for one index.

    Data are from JOVADO's local confirmed daily candle store.  Intraday
    1H/15m analysis stays out of this batch intentionally: opening an index
    must not fan out into hundreds of live provider requests.
    """
    now = time.time()
    cached = _CACHE.get(index_name)
    if cached and now - cached["time"] < _TTL_SEC:
        return cached["data"]

    with engine.connect() as con:
        meta = con.execute(
            text("SELECT category FROM india.indices WHERE index_name=:name"),
            {"name": index_name},
        ).mappings().first()
        if meta is None:
            return {"error": f"Unknown index: {index_name}"}
        rows = con.execute(
            text(
                """
                SELECT symbol, date, open, high, low, close, volume, deliv_pct
                FROM (
                    SELECT ic.symbol, p.date, p.open, p.high, p.low, p.close, p.volume, p.deliv_pct,
                           ROW_NUMBER() OVER (PARTITION BY ic.symbol ORDER BY p.date DESC) AS rank_desc
                    FROM india.index_constituents AS ic
                    JOIN india.prices AS p ON p.symbol = ic.symbol
                    WHERE ic.index_name=:name
                ) AS candle_history
                WHERE rank_desc <= 1800
                ORDER BY symbol, date
                """
            ),
            {"name": index_name},
        ).mappings().all()
        total = int(con.execute(
            text("SELECT COUNT(*) FROM india.index_constituents WHERE index_name=:name"),
            {"name": index_name},
        ).scalar_one())

    grouped: dict[str, list[dict]] = {}
    for row in rows:
        payload = dict(row)
        grouped.setdefault(str(payload.pop("symbol")), []).append(payload)

    candidates: list[dict] = []
    analysed = 0
    pending_count = 0
    as_of: str | None = None
    for symbol, history in grouped.items():
        frame = _as_history(history)
        if frame.empty:
            continue
        analysed += 1
        result = get_positional_candidate(symbol, frame)
        if result is not None:
            if result["status"] == "DATA_PENDING":
                pending_count += 1
                continue
            candidates.append(result)
            candidate_date = result["daily"]["as_of"]
            if candidate_date and (as_of is None or candidate_date > as_of):
                as_of = candidate_date

    order = {"READY_BULLISH": 0, "READY_BEARISH": 1, "WATCHING_BULLISH": 2, "WATCHING_BEARISH": 3, "DATA_PENDING": 4}
    candidates.sort(key=lambda item: (order.get(item["status"], 9), item["symbol"]))
    result = {
        "index_name": index_name,
        "category": meta["category"],
        "template": "POSITIONAL_M_W_D",
        "source": "TradON confirmed daily candles",
        "as_of": as_of,
        "universe_count": total,
        "analysed_count": analysed,
        "unavailable_count": total - analysed,
        "data_pending_count": pending_count,
        "candidates": candidates,
    }
    _CACHE[index_name] = {"data": result, "time": now}
    return result
