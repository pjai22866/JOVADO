from datetime import date

from fastapi import APIRouter, HTTPException

from app.engines.footprint.query import get_footprint

router = APIRouter(prefix="/api/footprint", tags=["footprint"])


@router.get("/{symbol}/daily/{day}")
def daily_footprint(symbol: str, day: date):
    result = get_footprint(symbol.upper(), "daily", day)
    if result is None:
        raise HTTPException(status_code=404, detail=f"No daily footprint computed for {symbol} on {day}")
    return result


@router.get("/{symbol}/weekly/{day}")
def weekly_footprint(symbol: str, day: date):
    """`day` is the week's last trading day (the date the weekly footprint
    is stored under -- see compute_weekly_footprint)."""
    result = get_footprint(symbol.upper(), "weekly", day)
    if result is None:
        raise HTTPException(status_code=404, detail=f"No weekly footprint computed for {symbol} covering {day}")
    return result
