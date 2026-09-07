from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.setup import get_setup_page

router = APIRouter(prefix="/api/research/setup", tags=["setup"])


@router.get("")
def setup(as_of_date: date | None = Query(None, alias="date")):
    return get_setup_page(as_of_date)
