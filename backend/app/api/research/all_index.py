from typing import Literal

from fastapi import APIRouter, HTTPException

from app.engines.research.all_index import get_index_constituents, get_index_overview, get_live_index_values
from app.engines.research.quicklook_chart import get_index_quicklook_chart
from app.engines.research.trend_analyzer import analyze_trend

router = APIRouter(prefix="/api/research/indices", tags=["all-index"])


@router.get("")
def list_indices():
    return {"indices": get_live_index_values()}


@router.get("/{index_name}/constituents")
def index_constituents(index_name: str):
    result = get_index_constituents(index_name)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/{index_name}/quicklook-chart")
def index_quicklook_chart(index_name: str, timeframe: Literal["15m", "1h", "1d", "1w", "1m"] = "1d"):
    return get_index_quicklook_chart(index_name, timeframe)


@router.get("/{index_name}/overview")
def index_overview(index_name: str):
    result = get_index_overview(index_name)
    if result is None:
        raise HTTPException(status_code=404, detail=f"unknown index '{index_name}'")
    return result


@router.get("/{index_name}/trend-analysis")
def index_trend_analysis(index_name: str):
    return analyze_trend(index_name, market="index")
