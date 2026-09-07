from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.tight_base_3w import get_tight_base_3w_page

router = APIRouter(prefix="/api/research/tight-base-3w", tags=["tight-base-3w"])


@router.get("")
def tight_base_3w(as_of_date: date | None = Query(None, alias="date")):
    return get_tight_base_3w_page(as_of_date)
