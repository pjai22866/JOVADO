from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.consolidation_21d import get_consolidation_21d_page

router = APIRouter(prefix="/api/research/consolidation-21d", tags=["consolidation-21d"])


@router.get("")
def consolidation_21d(as_of_date: date | None = Query(None, alias="date")):
    return get_consolidation_21d_page(as_of_date)
