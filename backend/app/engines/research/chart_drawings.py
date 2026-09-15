"""CRUD for chart_drawings -- persisted trendlines/horizontal lines/
rectangles/Fib retracements placed on lightweight-charts instances.
Drawings are canonical by symbol + timeframe; chart_context is retained
as source metadata for backward compatibility, never as a visibility
boundary.

Raw Core statements against engine.begin()/engine.connect(), same
pattern compute_scan_hub_context.py's upsert_scan_hub_context() uses --
not a Depends(get_db) ORM session, matching every other write path in
this codebase.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.chart_drawing import ChartDrawing


TIMEFRAME_ALIASES = {
    "15": "15m", "15min": "15m", "15minute": "15m", "15m": "15m",
    "60": "1h", "60m": "1h", "1hour": "1h", "hourly": "1h", "1h": "1h",
    "d": "1d", "day": "1d", "daily": "1d", "1d": "1d",
    "w": "1w", "week": "1w", "weekly": "1w", "1w": "1w",
    "m": "1m", "month": "1m", "monthly": "1m", "1mo": "1m", "1m": "1m",
}


def normalize_drawing_symbol(symbol: str) -> str:
    value = symbol.strip().upper()
    if value.startswith("NSE:"):
        value = value[4:]
    if value.endswith(".NS"):
        value = value[:-3]
    return value


def normalize_drawing_timeframe(timeframe: str) -> str:
    value = timeframe.strip().lower().replace(" ", "").replace("_", "")
    return TIMEFRAME_ALIASES.get(value, value)


def list_drawings(symbol: str, timeframe: str, chart_context: str | None = None) -> list[dict]:
    del chart_context  # legacy request parameter; scope is intentionally cross-surface
    symbol = normalize_drawing_symbol(symbol)
    timeframe = normalize_drawing_timeframe(timeframe)
    with engine.connect() as con:
        rows = con.execute(
            select(ChartDrawing).where(
                ChartDrawing.symbol == symbol,
                ChartDrawing.timeframe == timeframe,
            ).order_by(ChartDrawing.created_at)
        ).mappings().all()
    return [dict(r) for r in rows]


def create_drawing(drawing_id: str, symbol: str, timeframe: str, chart_context: str, tool_type: str, data: dict) -> dict:
    symbol = normalize_drawing_symbol(symbol)
    timeframe = normalize_drawing_timeframe(timeframe)
    with engine.begin() as con:
        statement = pg_insert(ChartDrawing).values(
                id=drawing_id,
                symbol=symbol,
                timeframe=timeframe,
                chart_context=chart_context,
                tool_type=tool_type,
                data=data,
            ).on_conflict_do_update(
                index_elements=[ChartDrawing.id],
                set_={
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "chart_context": chart_context,
                    "tool_type": tool_type,
                    "data": data,
                    "updated_at": datetime.now(timezone.utc),
                },
            )
        con.execute(statement)
        row = con.execute(select(ChartDrawing).where(ChartDrawing.id == drawing_id)).mappings().one()
    return dict(row)


def update_drawing(drawing_id: str, data: dict) -> dict | None:
    with engine.begin() as con:
        result = con.execute(
            update(ChartDrawing)
            .where(ChartDrawing.id == drawing_id)
            .values(data=data, updated_at=datetime.now(timezone.utc))
        )
        if result.rowcount == 0:
            return None
        row = con.execute(select(ChartDrawing).where(ChartDrawing.id == drawing_id)).mappings().one()
    return dict(row)


def delete_drawing(drawing_id: str) -> bool:
    with engine.begin() as con:
        result = con.execute(delete(ChartDrawing).where(ChartDrawing.id == drawing_id))
    return result.rowcount > 0
