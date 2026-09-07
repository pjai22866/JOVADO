from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.ind_strong import get_ind_strong_page

router = APIRouter(prefix="/api/research/ind-strong", tags=["ind-strong"])


@router.get("")
def ind_strong(as_of_date: date | None = Query(None, alias="date")):
    return get_ind_strong_page(as_of_date)
