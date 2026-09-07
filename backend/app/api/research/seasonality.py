from fastapi import APIRouter, HTTPException

from app.engines.research.seasonality import get_stock_seasonality

router = APIRouter(prefix="/api/research/seasonality", tags=["seasonality"])


@router.get("/{symbol}")
def seasonality(symbol: str):
    result = get_stock_seasonality(symbol.upper())
    if not result:
        raise HTTPException(status_code=404, detail=f"No seasonality data for {symbol}")
    return {"symbol": symbol.upper(), "months": result}
