from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.engines.research.chart_drawings import create_drawing, delete_drawing, list_drawings, update_drawing

router = APIRouter(prefix="/api/research/chart-drawings", tags=["chart-drawings"])

ChartContext = Literal["quicklook", "stock_profile", "chart_intelligence"]
ToolType = Literal["trendline", "horizontal_line", "rectangle", "fib_retracement"]


class ChartDrawingCreate(BaseModel):
    # Client-generated (crypto.randomUUID()) -- the primitive is created
    # and rendered locally before this request resolves, so the id must
    # be settled up front rather than reconciled after the fact.
    id: str
    symbol: str
    timeframe: str
    chart_context: ChartContext
    tool_type: ToolType
    data: dict


class ChartDrawingUpdate(BaseModel):
    data: dict


@router.get("")
def get_drawings(symbol: str, timeframe: str, chart_context: ChartContext | None = None):
    # chart_context remains accepted so old frontends do not break. It is
    # source metadata only; a saved drawing is shared across chart pages.
    return list_drawings(symbol, timeframe, chart_context)


@router.post("")
def post_drawing(body: ChartDrawingCreate):
    return create_drawing(body.id, body.symbol, body.timeframe, body.chart_context, body.tool_type, body.data)


@router.patch("/{drawing_id}")
def patch_drawing(drawing_id: str, body: ChartDrawingUpdate):
    result = update_drawing(drawing_id, body.data)
    if result is None:
        raise HTTPException(status_code=404, detail="Drawing not found")
    return result


@router.delete("/{drawing_id}", status_code=204)
def delete_drawing_endpoint(drawing_id: str):
    if not delete_drawing(drawing_id):
        raise HTTPException(status_code=404, detail="Drawing not found")
