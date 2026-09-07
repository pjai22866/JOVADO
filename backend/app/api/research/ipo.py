from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.ipo import get_ipo_page

router = APIRouter(prefix="/api/research/ipo", tags=["ipo"])


@router.get("")
def ipo(as_of_date: date | None = Query(None, alias="date")):
    return get_ipo_page(as_of_date)
