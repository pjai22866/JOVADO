from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.css import get_css_page

router = APIRouter(prefix="/api/research/css", tags=["css"])


@router.get("")
def css(as_of_date: date | None = Query(None, alias="date")):
    return get_css_page(as_of_date)
