from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.staircase_alerts import get_staircase_alerts_page

router = APIRouter(prefix="/api/research/staircase-alerts", tags=["staircase-alerts"])


@router.get("")
def staircase_alerts(as_of_date: date | None = Query(None, alias="date")):
    return get_staircase_alerts_page(as_of_date)
