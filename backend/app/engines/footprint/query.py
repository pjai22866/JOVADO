from datetime import date
from decimal import Decimal

from sqlalchemy import text

from app.db.base import engine


def _clean(row: dict) -> dict:
    return {k: (float(v) if isinstance(v, Decimal) else v) for k, v in row.items()}


def get_footprint(symbol: str, timeframe: str, day: date) -> dict | None:
    """timeframe: 'daily' | 'weekly'. For weekly, `day` is the date the
    footprint is stored under (its week's last trading day)."""
    with engine.connect() as con:
        candle = con.execute(
            text(
                "SELECT * FROM india.footprint_candles WHERE symbol=:symbol AND timeframe=:tf AND date=:day"
            ),
            {"symbol": symbol, "tf": timeframe, "day": day},
        ).mappings().fetchone()
        if candle is None:
            return None

        levels = con.execute(
            text(
                "SELECT * FROM india.footprint_levels WHERE symbol=:symbol AND timeframe=:tf AND date=:day "
                "ORDER BY price_level DESC"
            ),
            {"symbol": symbol, "tf": timeframe, "day": day},
        ).mappings().fetchall()

    return {"candle": _clean(dict(candle)), "levels": [_clean(dict(l)) for l in levels]}
