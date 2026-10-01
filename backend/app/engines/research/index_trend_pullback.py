"""Per-constituent Trend Pullback plan, limited to one local index member."""
from __future__ import annotations

from sqlalchemy import text

from app.db.base import engine
from app.engines.research.stock_profile import has_intraday_data, load_intraday_history, load_price_history, resample_ohlcv
from app.engines.research.trend_pullback import parent_active, read_40_pullback, read_trend_support


def _unavailable(timeframe: str) -> dict:
    return {
        "timeframe": timeframe,
        "state": "DATA_UNAVAILABLE",
        "rsi": None,
        "rsi_low": None,
        "entry_above": None,
        "invalid_below": None,
        "reason": "Stored intraday candles are unavailable for this constituent.",
        "as_of": None,
    }


def _leg(label: str, parents: bool, child: dict) -> dict:
    if not parents:
        return {"label": label, "state": "WAIT_PARENT_TREND", "entry": None, "invalidation": None, "reason": "The required higher-timeframe RSI 60-support trend is not active yet."}
    return {"label": label, "state": child["state"], "entry": child["entry_above"], "invalidation": child["invalid_below"], "reason": child["reason"]}


def get_index_constituent_trend_pullback(index_name: str, symbol: str) -> dict:
    symbol = symbol.strip().upper()
    with engine.connect() as con:
        exists = con.execute(text("SELECT 1 FROM india.index_constituents WHERE index_name=:index_name AND symbol=:symbol"), {"index_name": index_name, "symbol": symbol}).fetchone()
    if exists is None:
        return {"error": f"{symbol} is not a constituent of {index_name}."}

    daily_frame = load_price_history(symbol)
    monthly = read_trend_support(resample_ohlcv(daily_frame, "ME"), "1m")
    weekly = read_trend_support(resample_ohlcv(daily_frame, "W-FRI"), "1w")
    daily_trend = read_trend_support(daily_frame, "1d")
    daily_pullback = read_40_pullback(daily_frame, "1d")

    if has_intraday_data(symbol):
        hourly_frame = load_intraday_history(symbol, "1h")
        minute15_frame = load_intraday_history(symbol, "15m")
        hourly_trend = read_trend_support(hourly_frame, "1h")
        hourly_pullback = read_40_pullback(hourly_frame, "1h").payload()
        minute15_pullback = read_40_pullback(minute15_frame, "15m").payload()
    else:
        hourly_trend = read_trend_support(None, "1h")
        hourly_pullback = _unavailable("1h")
        minute15_pullback = _unavailable("15m")

    return {
        "index_name": index_name,
        "symbol": symbol,
        "template": "TREND_PULLBACK_60_TO_40",
        "trend": {"monthly": monthly.payload(), "weekly": weekly.payload(), "daily": daily_trend.payload(), "hourly": hourly_trend.payload()},
        "legs": [
            _leg("Positional: Monthly + Weekly → Daily 40", parent_active(monthly, weekly), daily_pullback.payload()),
            _leg("Swing: Weekly + Daily → 1H 40", parent_active(weekly, daily_trend), hourly_pullback),
            _leg("Intraday: Daily + 1H → 15m 40", parent_active(daily_trend, hourly_trend), minute15_pullback),
        ],
    }
