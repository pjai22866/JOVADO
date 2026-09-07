from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.vcp_daily import get_vcp_daily_page

router = APIRouter(prefix="/api/research/vcp-daily", tags=["vcp-daily"])


@router.get("")
def vcp_daily(as_of_date: date | None = Query(None, alias="date")):
    return get_vcp_daily_page(as_of_date)
