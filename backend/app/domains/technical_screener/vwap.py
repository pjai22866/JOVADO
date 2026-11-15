"""Session VWAP estimates from completed, consecutive 15-minute candles."""
from datetime import timedelta
from decimal import Decimal

from app.domains.technical_screener.ohlc import valid_ohlc

VWAP_INTERVAL = timedelta(minutes=15)
VWAP_CARDS = {
    f"cross_{direction}": {
        "id": f"cross_{direction}",
        "title": f"Close Crosses {direction.title()} VWAP",
        "group": "Session VWAP",
        "description": f"The latest completed 15-minute close crossed {direction} its session VWAP.",
        "bias": bias,
    }
    for direction, bias in (("above", "bullish"), ("below", "bearish"))
}


def evaluate_session_vwap(bars, *, cross_above):
    missing = {
        "status": "DATA_REQUIRED", "close": None, "previous_close": None,
        "vwap": None, "previous_vwap": None,
        "reason": "Requires two completed 15-minute candles and complete OHLCV from the session open.",
    }
    if len(bars) < 2:
        return missing

    volume = Decimal(0)
    weighted_price = Decimal(0)
    distance = None
    snapshots = []
    for row in bars:
        bar = valid_ohlc(row)
        if bar is None or bar.volume is None:
            return missing
        size = Decimal(bar.volume)
        if not size.is_finite() or size < 0:
            return missing
        volume += size
        weighted_price += (bar.high + bar.low + bar.close) * size
        denominator = 3 * volume
        distance = bar.close * denominator - weighted_price if denominator else None
        snapshots.append((bar.close, weighted_price / denominator if denominator else None, distance))

    previous, current = snapshots[-2:]
    if previous[2] is None or current[2] is None:
        return missing
    matched = previous[2] <= 0 < current[2] if cross_above else previous[2] >= 0 > current[2]
    return {
        "status": "MATCH" if matched else "NO_MATCH", "reason": None,
        "close": float(current[0]), "vwap": float(current[1]),
        "previous_close": float(previous[0]), "previous_vwap": float(previous[1]),
    }
