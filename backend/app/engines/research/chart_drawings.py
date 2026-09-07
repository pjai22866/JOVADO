"""CRUD for chart_drawings -- persisted trendlines/horizontal lines/
rectangles/Fib retracements placed on lightweight-charts instances
across QuickLookChart (Indices drilldown, Trend Analyzer, Scan Hub) and
PriceChart (Stock Profile). See ChartDrawing's own docstring for the
chart_context and single-user-app rationale.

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


def list_drawings(symbol: str, timeframe: str, chart_context: str) -> list[dict]:
    with engine.connect() as con:
        rows = con.execute(
            select(ChartDrawing).where(
                ChartDrawing.symbol == symbol,
                ChartDrawing.timeframe == timeframe,
                ChartDrawing.chart_context == chart_context,
            )
        ).mappings().all()
    return [dict(r) for r in rows]


def create_drawing(drawing_id: str, symbol: str, timeframe: str, chart_context: str, tool_type: str, data: dict) -> dict:
    with engine.begin() as con:
        con.execute(
            pg_insert(ChartDrawing).values(
                id=drawing_id,
                symbol=symbol,
                timeframe=timeframe,
                chart_context=chart_context,
                tool_type=tool_type,
                data=data,
            )
        )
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
