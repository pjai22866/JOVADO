from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.inside_bar import get_inside_bar_page

router = APIRouter(prefix="/api/research/inside-bar", tags=["inside-bar"])


@router.get("")
def inside_bar(as_of_date: date | None = Query(None, alias="date")):
    return get_inside_bar_page(as_of_date)
