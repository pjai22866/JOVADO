from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.ema20_chartink import get_ema20_chartink_page

router = APIRouter(prefix="/api/research/20-ema-chartink", tags=["20-ema-chartink"])


@router.get("")
def ema20_chartink(as_of_date: date | None = Query(None, alias="date")):
    return get_ema20_chartink_page(as_of_date)
