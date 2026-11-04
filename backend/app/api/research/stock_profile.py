from typing import Literal

from fastapi import APIRouter, HTTPException

from app.engines.research.breakout_retracement import detect_breakout_retracement
from app.engines.research.candle_similarity import get_candle_snapshots
from app.engines.research.corp_action import (
    get_announcements_feed,
    get_dividends_splits,
    get_industry_news,
    get_peers,
)
from app.engines.research.delivery_volume import get_delivery_volume, get_obv_summary
from app.engines.research.fo_data import (
    get_fo_snapshot,
    get_oi_buildup_history,
    get_oi_price_history,
    get_pcr_history,
    get_strike_oi_changes,
)
from app.engines.research.quicklook_chart import get_stock_quicklook_chart
from app.engines.research.seasonality_detail import get_seasonality_detail
from app.engines.research.stock_profile import get_chart_series, get_market_participation, get_overview, load_price_history
from app.engines.research.trend_analyzer import analyze_trend
from app.engines.smart_engine.cache import get_latest_verdict

router = APIRouter(prefix="/api/research/stock-profile", tags=["stock-profile"])


@router.get('/financial-history/official-inventory/{kind}')
def official_financial_inventory(kind: Literal['coverage','review']):
    from fastapi.responses import FileResponse
    from app.engines.research.financial_history import archive_root
    filename='official-financial-coverage.csv' if kind=='coverage' else 'official-financial-review-files.csv'
    path=archive_root()/filename
    if not path.is_file():raise HTTPException(status_code=404,detail='The official coverage audit is not available yet.')
    return FileResponse(path,media_type='text/csv',filename=filename)


@router.get("/financial-history/status")
def financial_history_status():
    from app.engines.research.financial_history import history_status
    return history_status()


@router.get("/{symbol}/financial-sources")
def stock_profile_financial_sources(symbol: str):
    from app.engines.research.financial_history import list_history_sources
    try:
        return {"symbol": symbol.upper(), "sources": list_history_sources(symbol)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{symbol}/financial-health")
def stock_profile_financial_health(symbol: str, source_id: str | None = None):
    from app.engines.research.financial_health import get_financial_health
    try:
        return get_financial_health(symbol,source_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{symbol}/financial-statements")
def stock_profile_financial_statements(symbol: str, source_id: str | None = None):
    from app.engines.research.company_financials import get_company_financials
    from app.engines.research.financial_history import load_selected_history
    try:
        if source_id:
            saved = load_selected_history(symbol,source_id)
            if saved is None:
                raise HTTPException(status_code=404, detail="This saved financial source is not available for the selected stock.")
            return saved
        return get_company_financials(symbol.upper())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{symbol}/company-disclosures")
def stock_profile_company_disclosures(symbol: str):
    from app.engines.research.company_disclosures import get_company_disclosures
    return get_company_disclosures(symbol.upper())


@router.get("/{symbol}")
def stock_profile_overview(symbol: str):
    result = get_overview(symbol.upper())
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/{symbol}/chart")
def stock_profile_chart(symbol: str, timeframe: Literal["1d", "1w", "1m", "15m", "1h"] = "1d"):
    result = get_chart_series(symbol.upper(), timeframe)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/{symbol}/quicklook-chart")
def stock_profile_quicklook_chart(symbol: str, timeframe: Literal["15m", "1h", "1d", "1w", "1m"] = "1d"):
    return get_stock_quicklook_chart(symbol.upper(), timeframe)


@router.get("/{symbol}/trend-analysis")
def stock_profile_trend_analysis(symbol: str):
    return analyze_trend(symbol.upper())


@router.get("/{symbol}/verdict")
def stock_profile_verdict(symbol: str):
    """Cache-only read, no on-demand compute fallback — thin endpoint for
    lightweight polling/refresh."""
    cached = get_latest_verdict(symbol.upper())
    if cached is None:
        raise HTTPException(status_code=404, detail=f"No cached verdict for {symbol}")
    return cached


@router.get("/{symbol}/delivery-volume")
def stock_profile_delivery_volume(symbol: str):
    df = load_price_history(symbol.upper())
    if len(df) == 0:
        raise HTTPException(status_code=404, detail=f"No price data for {symbol}")
    return get_delivery_volume(symbol.upper(), df)


@router.get("/{symbol}/market-participation")
def stock_profile_market_participation(symbol: str):
    """Shared price, delivery, volume and OBV observation for Stock Profile."""
    result = get_market_participation(symbol.upper())
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/{symbol}/obv")
def stock_profile_obv(symbol: str, timeframe: Literal["daily", "weekly", "monthly"] = "daily"):
    df = load_price_history(symbol.upper())
    if len(df) == 0:
        raise HTTPException(status_code=404, detail=f"No price data for {symbol}")
    return get_obv_summary(df, timeframe)


@router.get("/{symbol}/breakout-retracement")
def stock_profile_breakout_retracement(symbol: str, timeframe: Literal["daily", "weekly"] = "daily"):
    df = load_price_history(symbol.upper())
    if len(df) == 0:
        raise HTTPException(status_code=404, detail=f"No price data for {symbol}")
    result = detect_breakout_retracement(df, timeframe)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/{symbol}/candle-snapshots")
def stock_profile_candle_snapshots(symbol: str):
    df = load_price_history(symbol.upper())
    if len(df) == 0:
        raise HTTPException(status_code=404, detail=f"No price data for {symbol}")
    return get_candle_snapshots(symbol.upper(), df)


@router.get("/{symbol}/seasonality-detail")
def stock_profile_seasonality_detail(symbol: str):
    result = get_seasonality_detail(symbol.upper())
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


# F&O Data sub-tab — every endpoint below returns {"available": False}
# rather than 404 for the ~2,980 non-F&O-eligible symbols, matching the
# has_intraday_data()/oi_summary() convention: this is the normal,
# expected majority case, not an error condition.

@router.get("/{symbol}/fo-data/snapshot")
def stock_profile_fo_snapshot(symbol: str):
    return get_fo_snapshot(symbol.upper())


@router.get("/{symbol}/fo-data/oi-price-history")
def stock_profile_fo_oi_price_history(symbol: str, days: int = 60):
    return get_oi_price_history(symbol.upper(), days)


@router.get("/{symbol}/fo-data/pcr-history")
def stock_profile_fo_pcr_history(symbol: str, days: int = 30):
    return get_pcr_history(symbol.upper(), days)


@router.get("/{symbol}/fo-data/oi-buildup-history")
def stock_profile_fo_oi_buildup_history(symbol: str, days: int = 30):
    return get_oi_buildup_history(symbol.upper(), days)


@router.get("/{symbol}/fo-data/strike-oi-change")
def stock_profile_fo_strike_oi_change(symbol: str):
    return get_strike_oi_changes(symbol.upper())


# Corp Action sub-tab — dividends/splits (live yfinance) + peers (pure
# computation) never fail outright (empty lists at worst); the two feeds
# backed by external fetches (NSE + Google News) use the same
# {"available": False} convention as F&O data above.

@router.get("/{symbol}/corp-action/dividends-splits")
def stock_profile_corp_action_dividends_splits(symbol: str):
    return get_dividends_splits(symbol.upper())


@router.get("/{symbol}/corp-action/peers")
def stock_profile_corp_action_peers(symbol: str):
    return get_peers(symbol.upper())


@router.get("/{symbol}/corp-action/announcements")
def stock_profile_corp_action_announcements(symbol: str, days: int = 10):
    return get_announcements_feed(symbol.upper(), days_back=days)


@router.get("/{symbol}/corp-action/industry-news")
def stock_profile_corp_action_industry_news(symbol: str, days: int = 10):
    return get_industry_news(symbol.upper(), days_back=days)
