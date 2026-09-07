from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.cup_pattern import get_cup_pattern_page

router = APIRouter(prefix="/api/research/cup-pattern", tags=["cup-pattern"])


@router.get("")
def cup_pattern(as_of_date: date | None = Query(None, alias="date")):
    return get_cup_pattern_page(as_of_date)
