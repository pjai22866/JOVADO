from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.bullish_swing import get_bullish_swing_page

router = APIRouter(prefix="/api/research/bullish-swing", tags=["bullish-swing"])


@router.get("")
def bullish_swing(as_of_date: date | None = Query(None, alias="date")):
    return get_bullish_swing_page(as_of_date)
