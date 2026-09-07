from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.daily_breakout import get_daily_breakout_page

router = APIRouter(prefix="/api/research/daily-breakout", tags=["daily-breakout"])


@router.get("")
def daily_breakout(as_of_date: date | None = Query(None, alias="date")):
    return get_daily_breakout_page(as_of_date)
