from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.sr_swave import get_sr_swave_page

router = APIRouter(prefix="/api/research/sr-swave", tags=["sr-swave"])


@router.get("")
def sr_swave(as_of_date: date | None = Query(None, alias="date")):
    return get_sr_swave_page(as_of_date)
