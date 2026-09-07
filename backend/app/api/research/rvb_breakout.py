from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.rvb_breakout import get_rvb_breakout_page

router = APIRouter(prefix="/api/research/rvb-breakout", tags=["rvb-breakout"])


@router.get("")
def rvb_breakout(as_of_date: date | None = Query(None, alias="date")):
    return get_rvb_breakout_page(as_of_date)
