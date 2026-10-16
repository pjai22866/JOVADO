from fastapi import APIRouter, HTTPException, Query

from app.engines.research.seasonality import get_seasonality_workspace, get_stock_seasonality

router = APIRouter(prefix="/api/research/seasonality", tags=["seasonality"])


@router.get("/workspace")
def seasonality_workspace(
    month: int = Query(..., ge=1, le=12),
    direction: str = Query("positive", pattern="^(positive|negative)$"),
    min_years: int = Query(5, ge=1, le=50),
    min_win_rate: float = Query(50, ge=0, le=100),
    min_average_return: float = Query(0, ge=0, le=100),
    limit: int = Query(100, ge=1, le=250),
):
    """Seasonality Scanner over the JOVADO master monthly-return history."""
    return get_seasonality_workspace(
        month=month,
        direction=direction,
        min_years=min_years,
        min_win_rate=min_win_rate,
        min_average_return=min_average_return,
        limit=limit,
    )


@router.get("/{symbol}")
def seasonality(symbol: str):
    result = get_stock_seasonality(symbol.upper())
    if not result:
        raise HTTPException(status_code=404, detail=f"No seasonality data for {symbol}")
    return {"symbol": symbol.upper(), "months": result}
