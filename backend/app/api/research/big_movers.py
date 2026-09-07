from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.big_movers import get_big_movers_page

router = APIRouter(prefix="/api/research/big-movers", tags=["big-movers"])


@router.get("")
def big_movers(as_of_date: date | None = Query(None, alias="date")):
    return get_big_movers_page(as_of_date)
