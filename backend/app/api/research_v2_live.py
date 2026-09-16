from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from functools import lru_cache
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

from app.api.chart_intelligence import _access_token_source, _nse_equity_instruments
from app.engines.data.upstox.instruments import fetch_nse_fno_underlying_symbols
from app.db.base import get_db
from app.domains.research_v2.contracts import (
    CanonicalMarketSnapshot,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    TIMEFRAME_ORDER,
)
from app.domains.research_v2.calendar import ExchangeCalendar
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.domains.research_v2.orchestrator import (
    CanonicalResearchReport,
    ResearchOrchestrationRequest,
    build_canonical_research_report,
)
from app.integrations.market_data.research_v2_bridge import (
    AcquiredResearchSnapshot,
    ResearchTimeframeAcquisition,
    UpstoxResearchSnapshotService,
)
from app.integrations.market_data.research_v2_supplemental import (
    AcquiredSupplementalContext,
    PostgresSupplementalResearchService,
    SupplementalResearchView,
)
from app.integrations.market_data.upstox import HttpUpstoxCandleClient

router = APIRouter(prefix="/api/v1/research-v2", tags=["research-v2"])


class SymbolResearchRequest(ContractModel):
    symbol: str = Field(min_length=1, max_length=64, pattern=r"^[A-Z0-9&.-]+$")
    include_charts: bool = True


class ResearchChartBar(ContractModel):
    date: str = Field(min_length=10, max_length=64)
    open: Decimal = Field(gt=0)
    high: Decimal = Field(gt=0)
    low: Decimal = Field(gt=0)
    close: Decimal = Field(gt=0)
    volume: int | None = Field(default=None, ge=0)
    state: Literal["CONFIRMED", "DEVELOPING"]


class ResearchTimeframeChart(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    available: bool
    bars: tuple[ResearchChartBar, ...] = ()
    reason: str | None = None


class SymbolResearchResponse(ContractModel):
    report: CanonicalResearchReport
    supplemental: SupplementalResearchView
    acquisitions: tuple[ResearchTimeframeAcquisition, ...]
    charts: tuple[ResearchTimeframeChart, ...]
    confirmed_candle_analysis_only: Literal[True] = True
    live_quote_included: Literal[False] = False


def _chart_projection(snapshot: CanonicalMarketSnapshot) -> tuple[ResearchTimeframeChart, ...]:
    """Expose the acquired OHLCV snapshot without importing legacy analysis."""

    output: list[ResearchTimeframeChart] = []
    for frame in snapshot.timeframes:
        candles = (*frame.confirmed_candles, *(() if frame.developing_candle is None else (frame.developing_candle,)))
        bars = tuple(
            ResearchChartBar(
                date=(
                    candle.start_at.isoformat()
                    if frame.timeframe in {MarketTimeframe.HOURLY, MarketTimeframe.FIFTEEN_MINUTES}
                    else candle.trading_date.isoformat()
                ),
                open=candle.open,
                high=candle.high,
                low=candle.low,
                close=candle.close,
                volume=candle.volume,
                state=candle.state.value,
            )
            for candle in candles
        )
        output.append(
            ResearchTimeframeChart(
                timeframe=frame.timeframe,
                status=frame.status,
                available=bool(bars),
                bars=bars,
                reason=frame.reason,
            )
        )
    if tuple(item.timeframe for item in output) != TIMEFRAME_ORDER:
        raise ValueError("chart projection must use canonical timeframe order")
    return tuple(output)


class ResearchSnapshotService(Protocol):
    def acquire(
        self,
        *,
        symbol: str,
        as_of: datetime,
        calendar: ExchangeCalendar,
    ) -> AcquiredResearchSnapshot: ...


class SupplementalResearchService(Protocol):
    def acquire(self, *, snapshot: CanonicalMarketSnapshot) -> AcquiredSupplementalContext: ...


@lru_cache(maxsize=1)
def _nse_fno_underlying_symbols() -> set[str]:
    return fetch_nse_fno_underlying_symbols()


def get_research_snapshot_service(
    db: Session = Depends(get_db),
) -> ResearchSnapshotService:
    """Build a request-scoped, credential-safe raw-data acquisition service."""

    token_source = _access_token_source(db)
    if not token_source.get_access_token():
        raise HTTPException(status_code=503, detail="Upstox access token is not configured.")
    try:
        instruments = _nse_equity_instruments()
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Upstox instrument catalogue unavailable ({type(exc).__name__}).",
        ) from exc
    return UpstoxResearchSnapshotService(
        HttpUpstoxCandleClient(token_source),
        instruments,
    )


def get_supplemental_research_service(
    db: Session = Depends(get_db),
) -> SupplementalResearchService:
    try:
        eligible_symbols = _nse_fno_underlying_symbols()
    except Exception:
        # The report remains available when the BOD reference is unreachable;
        # F&O eligibility then stays UNKNOWN instead of being guessed.
        eligible_symbols = None
    return PostgresSupplementalResearchService(db, eligible_symbols=eligible_symbols)


@router.post("/symbol-report", response_model=SymbolResearchResponse)
def analyze_symbol_research(
    value: SymbolResearchRequest,
    service: ResearchSnapshotService = Depends(get_research_snapshot_service),
    supplemental_service: SupplementalResearchService = Depends(get_supplemental_research_service),
) -> SymbolResearchResponse:
    """Acquire raw Upstox candles and run only the clean-room Research v2 engines."""

    as_of = datetime.now(tz=UTC)
    try:
        calendar = build_nse_capital_market_calendar(
            as_of.astimezone(ZoneInfo("Asia/Kolkata")).year
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=503,
            detail="A verified NSE Capital Market calendar is unavailable for the current year.",
        ) from exc
    try:
        acquisition = service.acquire(
            symbol=value.symbol,
            as_of=as_of,
            calendar=calendar,
        )
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail=f"NSE equity symbol {value.symbol} was not found.",
        ) from exc
    supplemental = supplemental_service.acquire(snapshot=acquisition.snapshot)
    report = build_canonical_research_report(
        ResearchOrchestrationRequest(
            snapshot=acquisition.snapshot,
            market_session_state=acquisition.market_session_state,
            delivery=supplemental.delivery,
            derivatives=supplemental.derivatives,
            seasonality_history=supplemental.seasonality,
        )
    )
    return SymbolResearchResponse(
        report=report,
        supplemental=supplemental.response_view(),
        acquisitions=acquisition.acquisitions,
        charts=_chart_projection(acquisition.snapshot) if value.include_charts else (),
    )
