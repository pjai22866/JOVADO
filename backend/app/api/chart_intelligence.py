from datetime import UTC, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.base import get_db
from app.domains.chart_intelligence.advanced import analyze_advanced_input
from app.domains.chart_intelligence.contracts import (
    AnalysisReport,
    ContractModel,
    FrozenAnalysisInput,
    InstrumentRef,
    ProviderKind,
)
from app.domains.chart_intelligence.engine import analyze_frozen_input
from app.domains.chart_intelligence.providers import (
    ChartIntelligenceConfig,
    DataGateway,
    build_config_snapshot,
)
from app.domains.chart_intelligence.snapshot import assemble_frozen_snapshot
from app.engines.data.upstox.auth import get_active_token
from app.engines.data.upstox.instruments import fetch_nse_cash_instruments
from app.integrations.market_data.upstox import (
    HttpUpstoxCandleClient,
    MappingInstrumentKeyResolver,
    UpstoxAdapterUnavailable,
    UpstoxChartIntelligenceAdapter,
)
from app.domains.research_v2.contracts import MarketTimeframe
from app.domains.research_v2.live_candles import LiveCandleResponse
from app.domains.research_v2.nse_calendar import (
    NseCalendarManifest,
    build_nse_capital_market_calendar,
    nse_capital_market_manifest,
)
from app.integrations.market_data.upstox_live import UpstoxLiveCandleService
from app.services.equity_session_membership import database_session_policy

router = APIRouter(prefix="/api/v1/chart-intelligence", tags=["chart-intelligence"])


class LiveAnalysisRequest(ContractModel):
    symbol: str = Field(min_length=1, max_length=64, pattern=r"^[A-Z0-9&.-]+$")


class LiveCandleRequest(LiveAnalysisRequest):
    timeframe: MarketTimeframe


class _ResolvedAccessTokenSource:
    """One request-scoped token selected without exposing it to the response."""

    def __init__(self, value: str | None):
        self._value = value

    def get_access_token(self) -> str | None:
        return self._value


@lru_cache(maxsize=1)
def _nse_equity_instruments() -> dict[str, str]:
    """Verified cash identities, including dated T2T/SME securities."""
    return fetch_nse_cash_instruments()


def _has_manual_access_token() -> bool:
    token = settings.upstox_access_token
    return bool(token and token.get_secret_value().strip())


def _access_token_source(db: Session) -> _ResolvedAccessTokenSource:
    oauth_token = get_active_token(db)
    if oauth_token is not None:
        return _ResolvedAccessTokenSource(oauth_token.access_token)
    manual_token = settings.upstox_access_token
    return _ResolvedAccessTokenSource(
        manual_token.get_secret_value().strip() if manual_token else None
    )


def _session_clock_state(now: datetime, symbol: str | None = None) -> str:
    ist_now = now.astimezone(ZoneInfo("Asia/Kolkata"))
    try:
        calendar = build_nse_capital_market_calendar(ist_now.year)
    except ValueError:
        return "EXPECTED_CLOSED"
    if symbol:
        from app.services.equity_session_membership import archived_session_policy
        try:
            session = archived_session_policy().resolve(symbol, ist_now.date())
        except ValueError:
            return 'EXPECTED_CLOSED'
        if session.membership.eligible is None and session.continuous_close <= ist_now < session.daily_final_at:
            return 'UNKNOWN'
        return 'EXPECTED_OPEN' if session.opens_at <= ist_now < session.continuous_close else 'EXPECTED_CLOSED'
    return "EXPECTED_OPEN" if calendar.is_open_at(ist_now) else "EXPECTED_CLOSED"


@router.get("/calendar/{year}", response_model=NseCalendarManifest)
def chart_intelligence_calendar(year: int) -> NseCalendarManifest:
    """Expose the audited NSE Capital Market manifest used by candle finality."""

    try:
        return nse_capital_market_manifest(year)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/config", response_model=ChartIntelligenceConfig)
def chart_intelligence_config() -> ChartIntelligenceConfig:
    """Return policy/configuration state without contacting any dependency."""

    upstox_configured = _has_manual_access_token() or all(
        (settings.upstox_api_key, settings.upstox_api_secret, settings.upstox_redirect_uri)
    )
    return build_config_snapshot(
        upstox_configured=upstox_configured,
        database_configured=bool(settings.database_url),
        live_analysis_enabled=_has_manual_access_token(),
    )


@router.post("/analyze", response_model=AnalysisReport)
def analyze_chart_intelligence(value: FrozenAnalysisInput) -> AnalysisReport:
    """Analyze an explicit frozen input bundle; never fetch provider data here."""

    return analyze_frozen_input(value)


@router.post("/live")
def analyze_live_chart_intelligence(
    value: LiveAnalysisRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Fetch verified closed Upstox candles and run the compatibility report."""

    token_source = _access_token_source(db)
    if not token_source.get_access_token():
        raise HTTPException(status_code=503, detail="Upstox access token is not configured.")
    symbol = value.symbol.strip().upper()
    try:
        instrument_key = _nse_equity_instruments().get(symbol)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Upstox instrument catalogue unavailable ({type(exc).__name__}).",
        ) from exc
    if instrument_key is None:
        raise HTTPException(status_code=404, detail=f"NSE equity symbol {symbol} was not found.")

    instrument = InstrumentRef(
        instrument_id=f"NSE_EQ:{symbol}",
        symbol=symbol,
        exchange="NSE",
        instrument_type="equity",
    )
    adapter = UpstoxChartIntelligenceAdapter(
        HttpUpstoxCandleClient(token_source),
        MappingInstrumentKeyResolver({instrument.instrument_id: instrument_key}),
        session_policy=database_session_policy(db),
    )
    snapshot = assemble_frozen_snapshot(
        DataGateway({ProviderKind.UPSTOX: adapter}),
        instrument=instrument,
        as_of=datetime.now(tz=UTC),
    )
    report = analyze_advanced_input(snapshot.analysis_input)
    report["acquisition"] = [item.model_dump(mode="json") for item in snapshot.acquisitions]
    return report


@router.post("/quote")
def chart_intelligence_live_quote(
    value: LiveAnalysisRequest,
    db: Session = Depends(get_db),
    full: bool = False,
) -> dict:
    """Return one credential-safe Upstox LTP snapshot for lightweight UI polling."""

    now = datetime.now(tz=UTC)
    symbol = value.symbol.strip().upper()
    token_source = _access_token_source(db)
    if not token_source.get_access_token():
        return {
            "symbol": symbol,
            "status": "TOKEN_REQUIRED",
            "session_clock_state": _session_clock_state(now, symbol),
            "message": "Generate and save a fresh Upstox access token to enable live LTP.",
        }
    try:
        instrument_key = _nse_equity_instruments().get(symbol)
    except Exception as exc:
        return {
            "symbol": symbol,
            "status": "UNAVAILABLE",
            "session_clock_state": _session_clock_state(now, symbol),
            "message": f"Instrument catalogue unavailable ({type(exc).__name__}).",
        }
    if instrument_key is None:
        raise HTTPException(status_code=404, detail=f"NSE equity symbol {symbol} was not found.")

    client = HttpUpstoxCandleClient(token_source)
    try:
        quote = client.fetch_ltp(instrument_key=instrument_key, full=True) if full else client.fetch_ltp(instrument_key=instrument_key)
    except UpstoxAdapterUnavailable as exc:
        token_invalid = str(exc) == "upstox_quote_token_invalid"
        return {
            "symbol": symbol,
            "status": "TOKEN_INVALID" if token_invalid else "UNAVAILABLE",
            "session_clock_state": _session_clock_state(now, symbol),
            "message": (
                "Saved Upstox token is expired or invalid. Generate a fresh token to restore live LTP."
                if token_invalid
                else "Live Upstox quote is temporarily unavailable. Closed-candle analysis remains available."
            ),
        }

    change = quote.last_price - quote.previous_close if quote.previous_close is not None else None
    change_pct = change / quote.previous_close * 100 if change is not None and quote.previous_close else None
    return {
        "symbol": symbol,
        "status": "LIVE",
        "session_clock_state": _session_clock_state(now, symbol),
        "ltp": quote.last_price,
        "previous_close": quote.previous_close,
        "change": round(change, 2) if change is not None else None,
        "change_pct": round(change_pct, 2) if change_pct is not None else None,
        "last_traded_quantity": quote.last_traded_quantity,
        "volume": quote.volume,
        "retrieved_at": quote.retrieved_at.isoformat(),
        "open": getattr(quote, "open", None),
        "high": getattr(quote, "high", None),
        "low": getattr(quote, "low", None),
        "lower_circuit": getattr(quote, "lower_circuit", None),
        "upper_circuit": getattr(quote, "upper_circuit", None),
        "reference_price": getattr(quote, "reference_price", None),
        "last_trade_time": getattr(quote, "last_trade_time", None),
        "session_timestamp": getattr(quote, "session_timestamp", None),
        "source": "upstox_market_quote_v3",
        "message": "Live LTP is a preview; trade decisions still use confirmed closed candles.",
    }


@router.post("/live-candle", response_model=LiveCandleResponse)
def chart_intelligence_live_candle(
    value: LiveCandleRequest,
    db: Session = Depends(get_db),
) -> LiveCandleResponse:
    """Return one display-only developing candle without changing decision inputs."""

    now = datetime.now(tz=UTC)
    symbol = value.symbol.strip().upper()
    token_source = _access_token_source(db)
    if not token_source.get_access_token():
        return LiveCandleResponse(
            symbol=symbol,
            timeframe=value.timeframe,
            status="UNAVAILABLE",
            as_of=now,
            quality_flags=("access_token_not_configured",),
            message="Generate and save a fresh Upstox access token to enable developing candles.",
        )
    try:
        instrument_key = _nse_equity_instruments().get(symbol)
    except Exception as exc:
        return LiveCandleResponse(
            symbol=symbol,
            timeframe=value.timeframe,
            status="UNAVAILABLE",
            as_of=now,
            quality_flags=(f"instrument_catalogue_unavailable:{type(exc).__name__}",),
            message="The Upstox instrument catalogue is temporarily unavailable.",
        )
    if instrument_key is None:
        raise HTTPException(status_code=404, detail=f"NSE equity symbol {symbol} was not found.")

    try:
        return UpstoxLiveCandleService(HttpUpstoxCandleClient(token_source), session_policy=database_session_policy(db)).fetch(
            symbol=symbol,
            instrument_key=instrument_key,
            timeframe=value.timeframe,
            requested_at=now.astimezone(ZoneInfo("Asia/Kolkata")),
        )
    except UpstoxAdapterUnavailable as exc:
        return LiveCandleResponse(
            symbol=symbol,
            timeframe=value.timeframe,
            status="UNAVAILABLE",
            as_of=now,
            quality_flags=(str(exc),),
            message="The live candle is temporarily unavailable; confirmed chart history remains valid.",
        )
