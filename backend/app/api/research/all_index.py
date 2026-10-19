from typing import Literal

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.engines.research.all_index import get_index_constituents, get_index_overview, get_live_index_values, get_sector_rotation_radar
from app.engines.research.quicklook_chart import get_index_quicklook_chart
from app.engines.research.nse_deals import get_index_official_deals
from app.engines.research.sector_relative_strength import get_index_relative_strength, get_sector_relative_strength
from app.engines.research.index_relative_strength import get_index_stock_relative_strength
from app.engines.research.index_gfs_candidates import get_index_gfs_candidates
from app.engines.research.all_index_gfs_radar import get_all_index_gfs_radar
from app.engines.research.index_trend_pullback import get_index_constituent_trend_pullback
from app.engines.research.nse_index_membership import get_all_index_membership_audits, get_all_sector_membership_audits, get_index_membership_audit, sync_index_membership
from app.engines.research.trend_analyzer import analyze_trend
from app.db.base import SessionLocal
from app.db.models.market_refresh_run import MarketRefreshRun
from app.services.market_reports import latest_market_report
from app.services.data_health import get_data_health, get_latest_cash_data
from app.engines.research.sector_stock_action_desk import get_sector_stock_action_desk
from app.engines.research.market_maps import get_market_map

router = APIRouter(prefix="/api/research/indices", tags=["all-index"])


@router.get("")
def list_indices():
    return {"indices": get_live_index_values()}


@router.get("/sector-rotation")
def sector_rotation_radar():
    return get_sector_rotation_radar()


@router.get("/sector-relative-strength")
def sector_relative_strength(days: int = 20):
    result = get_sector_relative_strength(days)
    if "error" in result:
        raise HTTPException(status_code=422, detail=result["error"])
    return result


@router.get("/index-relative-strength")
def index_relative_strength(days: int = 20):
    """All non-F&O index groups versus Nifty 50, never sector-only."""
    result = get_index_relative_strength(days)
    if "error" in result:
        raise HTTPException(status_code=422, detail=result["error"])
    return result


@router.get("/sector-official-membership-audit")
def sector_official_membership_audit():
    return get_all_sector_membership_audits()


@router.get("/official-membership-audit")
def official_membership_audit():
    return get_all_index_membership_audits()


@router.get("/market-refresh-status")
def market_refresh_status():
    """Latest after-market refresh, for freshness badges in the report UI."""
    try:
        with SessionLocal() as db:
            run = db.execute(
                select(MarketRefreshRun)
                .where(MarketRefreshRun.pipeline_key == "daily_market_refresh")
                .order_by(MarketRefreshRun.started_at.desc())
                .limit(1)
            ).scalar_one_or_none()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Market refresh history is temporarily unavailable") from exc

    if run is None:
        return {"available": False, "message": "No after-market refresh has run yet."}

    return {
        "available": True,
        "run_id": run.run_id,
        "market_date": run.market_date.isoformat(),
        "status": run.status,
        "started_at": run.started_at.isoformat(),
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "sync_ok": run.summary.get("sync_ok") if run.summary else None,
        "error": run.error,
    }


@router.get("/data-health")
def data_health():
    """One source-of-truth health view for every data-driven workspace."""
    return get_data_health()


@router.get("/data-health/latest-cash")
def latest_cash_data(q: str = "", limit: int = 100):
    """Latest canonical cash + delivery rows shown in Data Health."""
    return get_latest_cash_data(query=q, limit=limit)


@router.get("/market-reports/{report_kind}")
def latest_report(report_kind: Literal["daily", "weekly"]):
    try:
        report = latest_market_report(report_kind)
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Market reports are temporarily unavailable") from exc
    if report is None:
        return {
            "available": False,
            "message": f"No {report_kind} report has been generated yet.",
        }
    return {"available": True, "report": report}


@router.get("/sector-stock-action-desk")
def sector_stock_action_desk(days: int = 20):
    result = get_sector_stock_action_desk(days)
    if "error" in result:
        raise HTTPException(status_code=422, detail=result["error"])
    return result


@router.get("/gfs-radar")
def all_index_gfs_radar():
    """Independent RSI–GFS scan over every loaded index constituent universe."""
    result = get_all_index_gfs_radar()
    if "error" in result:
        raise HTTPException(status_code=422, detail=result["error"])
    return result


@router.get("/market-maps")
def market_maps(mode: Literal["market", "fno", "delivery"] = "market", days: int = 20):
    """Confirmed-close Research heatmap data for the official index universe."""
    result = get_market_map(mode, days)
    if "error" in result:
        raise HTTPException(status_code=422, detail=result["error"])
    return result


@router.get("/{index_name}/official-deals")
def index_official_deals(index_name: str):
    result = get_index_official_deals(index_name)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/{index_name}/stock-relative-strength")
def index_stock_relative_strength(index_name: str, days: int = 20):
    result = get_index_stock_relative_strength(index_name, days)
    if "error" in result:
        raise HTTPException(status_code=422, detail=result["error"])
    return result


@router.get("/{index_name}/official-membership")
def index_official_membership(index_name: str):
    result = get_index_membership_audit(index_name)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.post("/{index_name}/official-membership/sync")
def sync_official_membership(index_name: str):
    result = sync_index_membership(index_name)
    if "error" in result:
        raise HTTPException(status_code=422, detail=result["error"])
    return result


@router.get("/{index_name}/constituents")
def index_constituents(index_name: str):
    result = get_index_constituents(index_name)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/{index_name}/gfs-candidates")
def index_gfs_candidates(index_name: str):
    result = get_index_gfs_candidates(index_name)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/{index_name}/constituents/{symbol}/trend-pullback")
def index_constituent_trend_pullback(index_name: str, symbol: str):
    result = get_index_constituent_trend_pullback(index_name, symbol)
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
