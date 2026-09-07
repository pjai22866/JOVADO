from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.vcp_weekly import get_vcp_weekly_page

router = APIRouter(prefix="/api/research/vcp-weekly", tags=["vcp-weekly"])


@router.get("")
def vcp_weekly(as_of_date: date | None = Query(None, alias="date")):
    return get_vcp_weekly_page(as_of_date)
