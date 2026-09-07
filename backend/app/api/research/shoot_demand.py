from datetime import date

from fastapi import APIRouter, Query

from app.engines.research.shoot_demand import get_shoot_demand_page

router = APIRouter(prefix="/api/research/shoot-demand", tags=["shoot-demand"])


@router.get("")
def shoot_demand(as_of_date: date | None = Query(None, alias="date")):
    return get_shoot_demand_page(as_of_date)
