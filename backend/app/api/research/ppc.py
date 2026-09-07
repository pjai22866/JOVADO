from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.ppc import get_ppc_page

router = APIRouter(prefix="/api/research/ppc", tags=["ppc"])


@router.get("")
def ppc(as_of_date: date | None = Query(None, alias="date")):
    return get_ppc_page(as_of_date)
