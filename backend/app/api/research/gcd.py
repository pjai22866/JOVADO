from fastapi import APIRouter, HTTPException, Query

from app.engines.research.gcd_cycle import get_gcd_cycle_report
from app.engines.research.gcd_cycle_radar import get_gcd_cycle_radar

router = APIRouter(prefix="/api/research/gcd", tags=["gcd"])


@router.get("/radar")
def gcd_cycle_radar(
    horizon_days: int = Query(default=30, ge=1, le=366),
    stage: str = Query(default="all", pattern="^(all|ready|watch|cycle)$"),
    cycle_month: int | None = Query(default=None, ge=1, le=12),
):
    return get_gcd_cycle_radar(
        horizon_days=horizon_days,
        stage=stage,
        cycle_month=cycle_month,
    )


@router.get("/{symbol}")
def gcd_cycle_report(
    symbol: str,
    cycle_id: str | None = Query(default=None),
    review_year: int | None = Query(default=None, ge=1990, le=2100),
):
    result = get_gcd_cycle_report(symbol, cycle_id=cycle_id, review_year=review_year)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result
