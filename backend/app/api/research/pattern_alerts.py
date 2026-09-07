from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.pattern_alerts import get_pattern_alerts_page

router = APIRouter(prefix="/api/research/pattern-alerts", tags=["pattern-alerts"])


@router.get("")
def pattern_alerts(
    as_of_date: date | None = Query(None, alias="date"),
    above_sma_50: bool = Query(False),
    above_sma_200: bool = Query(False),
):
    return get_pattern_alerts_page(as_of_date, above_sma_50=above_sma_50, above_sma_200=above_sma_200)
