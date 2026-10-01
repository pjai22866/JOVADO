"""On-demand constituent relative-strength comparison for one index.

The Indices page starts with sector breadth.  This module runs only after a
user opens a sector and chooses a period, then compares every constituent
with both the selected index and Nifty 50.  It intentionally returns raw,
inspectable measures rather than a composite score or automatic trade call.
"""
from __future__ import annotations

import threading
import time

import pandas as pd
from sqlalchemy import text

from app.db.base import engine

_ALLOWED_WINDOWS = {5, 10, 20, 60, 120}
_TTL_SECONDS = 20 * 60
_CACHE: dict[tuple[str, int], dict] = {}
_LOCK = threading.Lock()


def _index_closes(ticker: str, days: int) -> pd.Series:
    import yfinance as yf

    closes = yf.Ticker(ticker).history(period=f"{max(60, days * 3)}d")["Close"].dropna()
    # Local stock candles use date values, so discard Yahoo's timezone/time
    # component before aligning the two reliable close series.
    closes.index = pd.Index([item.date() for item in closes.index])
    return closes.tail(days + 1)


def _return_pct(series: pd.Series) -> float:
    return float((series.iloc[-1] / series.iloc[0] - 1) * 100)


def _positive_streak(series: pd.Series) -> int:
    value = 0
    for item in reversed(series.tolist()):
        if item > 0:
            value += 1
        else:
            break
    return value


def get_index_stock_relative_strength(index_name: str, days: int) -> dict:
    """Return each constituent's confirmed-close relative performance.

    Both comparison legs are visible: a stock can beat Nifty but lag its own
    strong sector, or vice versa.  Missing history is omitted rather than
    filled or estimated.
    """
    if days not in _ALLOWED_WINDOWS:
        return {"error": "days must be one of 5, 10, 20, 60 or 120"}
    key = (index_name, days)
    cached = _CACHE.get(key)
    if cached and time.time() - cached["time"] < _TTL_SECONDS:
        return cached["data"]

    with _LOCK:
        cached = _CACHE.get(key)
        if cached and time.time() - cached["time"] < _TTL_SECONDS:
            return cached["data"]
        with engine.connect() as con:
            meta = con.execute(
                text("SELECT ticker FROM india.indices WHERE index_name=:name"),
                {"name": index_name},
            ).mappings().first()
            benchmark = con.execute(
                text("SELECT ticker FROM india.indices WHERE index_name='Nifty 50'"),
            ).scalar()
            symbols = [row[0] for row in con.execute(
                text("SELECT symbol FROM india.index_constituents WHERE index_name=:name ORDER BY symbol"),
                {"name": index_name},
            ).fetchall()]
            if meta is None:
                return {"error": f"Unknown index: {index_name}"}
            if not meta["ticker"] or not benchmark:
                return {"error": "Benchmark history is unavailable for this index"}
            raw_prices = con.execute(
                text("""
                    SELECT symbol, date, close
                    FROM (
                        SELECT symbol, date, close,
                               ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date DESC) AS row_number
                        FROM india.prices
                        WHERE symbol = ANY(:symbols)
                    ) recent
                    WHERE row_number <= :limit
                    ORDER BY symbol, date
                """),
                {"symbols": symbols, "limit": days + 1},
            ).fetchall() if symbols else []

        try:
            sector = _index_closes(str(meta["ticker"]), days)
            nifty = _index_closes(str(benchmark), days)
        except Exception:
            return {"error": "Index close history is temporarily unavailable"}
        if len(sector) < 2 or len(nifty) < 2:
            return {"error": "Not enough confirmed index history for this comparison"}

        grouped: dict[str, list[tuple]] = {}
        for symbol, date, close in raw_prices:
            if close is not None:
                grouped.setdefault(symbol, []).append((date, float(close)))

        rows: list[dict] = []
        for symbol, values in grouped.items():
            stock = pd.Series(dict(values)).sort_index().tail(days + 1)
            joined = pd.concat({"stock": stock, "sector": sector, "nifty": nifty}, axis=1, join="inner").dropna().tail(days + 1)
            if len(joined) < max(4, min(days + 1, 6)):
                continue
            stock_return = _return_pct(joined["stock"])
            sector_return = _return_pct(joined["sector"])
            nifty_return = _return_pct(joined["nifty"])
            stock_daily = joined["stock"].pct_change().dropna()
            sector_daily = joined["sector"].pct_change().dropna()
            nifty_daily = joined["nifty"].pct_change().dropna()
            versus_nifty = stock_daily - nifty_daily
            versus_sector = stock_daily - sector_daily
            rows.append({
                "symbol": symbol,
                "days": len(joined) - 1,
                "stock_return_pct": round(stock_return, 2),
                "sector_return_pct": round(sector_return, 2),
                "nifty_return_pct": round(nifty_return, 2),
                "vs_sector_pct": round(stock_return - sector_return, 2),
                "vs_nifty_pct": round(stock_return - nifty_return, 2),
                "beat_sector_days": int((versus_sector > 0).sum()),
                "beat_nifty_days": int((versus_nifty > 0).sum()),
                "sector_outperform_streak_days": _positive_streak(versus_sector),
                "nifty_outperform_streak_days": _positive_streak(versus_nifty),
            })
        rows.sort(key=lambda item: (item["vs_nifty_pct"], item["vs_sector_pct"]), reverse=True)
        data = {
            "index_name": index_name,
            "window_days": days,
            "source": "confirmed stock closes compared with index and Nifty 50 closes",
            "stocks": rows,
        }
        _CACHE[key] = {"data": data, "time": time.time()}
        return data
