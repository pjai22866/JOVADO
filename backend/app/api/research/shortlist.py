from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.shortlist import get_shortlist_page

router = APIRouter(prefix="/api/research/shortlist", tags=["shortlist"])


@router.get("")
def shortlist(as_of_date: date | None = Query(None, alias="date")):
    return get_shortlist_page(as_of_date)
