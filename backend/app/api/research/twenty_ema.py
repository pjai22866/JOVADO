from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.twenty_ema import get_ema20_page

router = APIRouter(prefix="/api/research/20-ema", tags=["20-ema"])


@router.get("")
def twenty_ema(as_of_date: date | None = Query(None, alias="date")):
    return get_ema20_page(as_of_date)
