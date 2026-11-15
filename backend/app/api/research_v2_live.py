from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from functools import lru_cache
import logging
from typing import Any, Literal, Protocol
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.api.chart_intelligence import _access_token_source, _nse_equity_instruments
from app.domains.chart_intelligence.contracts import SessionWindowMetadata
from app.engines.data.upstox.instruments import fetch_nse_fno_underlying_symbols, fetch_nse_index_instruments
from app.services.equity_session_membership import database_session_policy
from app.domains.research_v2.relative_strength import BenchmarkSnapshot, BenchmarkKind
from app.integrations.market_data.research_v2_context import acquire_official_events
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
from app.domains.research_v2.setup_monitor import SetupMonitorResult, SetupMonitorTransition, build_monitor_observation
from app.domains.research_v2.historical_validation import HistoricalOutcome, evaluate_historical_plan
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
from app.services.setup_monitor_store import list_recent_events, record_observation
from app.services.research_comparison import compare_engines as _compare_engines
from app.services.research_replay_store import ReplayHistory, load_replays, observe_replays

router = APIRouter(prefix="/api/v1/research-v2", tags=["research-v2"])


def _native_json(value: Any) -> Any:
    """Convert provider/numpy scalar leakage to JSON-native values at the API edge."""
    if isinstance(value, dict):
        return {key: _native_json(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_native_json(item) for item in value]
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return item()
        except (TypeError, ValueError):
            pass
    return value


@router.get("/setup-history", response_model=tuple[SetupMonitorTransition, ...])
def setup_history(
    symbol: str = Query(pattern=r"^[A-Z0-9&.-]+$", max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """Saved history is readable even when the market-data provider is offline."""
    return list_recent_events(db, symbol, limit, offset)


class SymbolResearchRequest(ContractModel):
    symbol: str = Field(min_length=1, max_length=64, pattern=r"^[A-Z0-9&.-]+$")
    include_charts: bool = True
    include_comparison: bool = False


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
    quality_flags: tuple[str, ...] = ()


class HistoricalLaneValidation(ContractModel):
    timeframe: MarketTimeframe
    family: str | None = None
    direction: str | None = None
    outcome: HistoricalOutcome
    bars_elapsed: int = 0
    note: str


class SymbolResearchResponse(ContractModel):
    report: CanonicalResearchReport
    supplemental: SupplementalResearchView
    acquisitions: tuple[ResearchTimeframeAcquisition, ...]
    charts: tuple[ResearchTimeframeChart, ...]
    confirmed_candle_analysis_only: Literal[True] = True
    live_quote_included: Literal[False] = False
    comparison: dict | None = None
    context_sources: tuple[dict, ...] = ()
    historical_validation: tuple[HistoricalLaneValidation, ...] = ()
    cash_session: SessionWindowMetadata | None = None
    expected_daily_session: date | None = None
    execution_history: ReplayHistory | None = None


class SymbolMonitorResponse(ContractModel):
    monitor: SetupMonitorResult
    recent_events: tuple[SetupMonitorTransition, ...] = ()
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
                quality_flags=frame.quality_flags,
            )
        )
    if tuple(item.timeframe for item in output) != TIMEFRAME_ORDER:
        raise ValueError("chart projection must use canonical timeframe order")
    return tuple(output)


def _historical_validation(report: CanonicalResearchReport, snapshot: CanonicalMarketSnapshot) -> tuple[HistoricalLaneValidation, ...]:
    """Validate the currently released plan against candles after its entry.

    This endpoint checks the current plan only. It does not persist an older
    entry across refreshes and cannot certify fills or completed trade returns.
    """
    registry = report.strategy_registry
    output: list[HistoricalLaneValidation] = []
    for lane in registry.lanes:
        candidate_id = lane.preferred_candidate_id or lane.focus_candidate_id
        candidate = next((item for item in lane.candidates if item.candidate_id == candidate_id), None)
        frame = next(item for item in snapshot.timeframes if item.timeframe == lane.timeframe)
        if candidate is None:
            output.append(HistoricalLaneValidation(timeframe=lane.timeframe, outcome=HistoricalOutcome.NO_PLAN, note="No candidate is available for this lane."))
            continue
        result = evaluate_historical_plan(
            plan=candidate.plan,
            direction=candidate.direction,
            candles=frame.confirmed_candles,
            entry_index=max(0, len(frame.confirmed_candles) - 1),
        )
        note = result.note
        if result.outcome == HistoricalOutcome.OPEN and result.bars_elapsed == 0:
            note = "Current plan only: no later confirmed candles are available. Entry fill, historical trade performance and costs are not verified."
        output.append(HistoricalLaneValidation(timeframe=lane.timeframe, family=candidate.family.value, direction=candidate.direction.value, outcome=result.outcome, bars_elapsed=result.bars_elapsed, note=note))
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


@lru_cache(maxsize=1)
def _index_instruments():
    return fetch_nse_index_instruments()


def get_research_snapshot_service(
    db: Session = Depends(get_db),
) -> ResearchSnapshotService:
    """Build a request-scoped, credential-safe raw-data acquisition service."""

    token_source = _access_token_source(db)
    if not token_source.get_access_token():
        raise HTTPException(status_code=503, detail="Upstox access token is not configured.")
    try:
        instruments = dict(_nse_equity_instruments())
        try:
            instruments.update(_index_instruments())
        except Exception:
            pass  # Target-stock analysis remains available without index catalogue.
        for row in db.execute(text("SELECT index_name,upstox_instrument_key FROM india.indices WHERE upstox_instrument_key IS NOT NULL")).mappings():
            if row['upstox_instrument_key'].startswith('NSE_INDEX|'):
                instruments[row['index_name'].upper()] = row['upstox_instrument_key']
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Upstox instrument catalogue unavailable ({type(exc).__name__}).",
        ) from exc
    return UpstoxResearchSnapshotService(
        HttpUpstoxCandleClient(token_source),
        instruments,
        session_policy=database_session_policy(db),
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


def _build_symbol_research(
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
    context_sources = []
    index_snapshots = {}
    for index_symbol in ("NIFTY", "INDIA VIX"):
        try:
            companion = service.acquire(symbol=index_symbol, as_of=acquisition.snapshot.as_of, calendar=calendar)
            if not companion.snapshot.instrument.instrument_id.startswith("NSE_INDEX|"):
                raise ValueError("Benchmark did not resolve to an NSE index")
            index_snapshots[index_symbol] = companion.snapshot
            context_sources.append({"name": index_symbol, "status": companion.snapshot.status.value if hasattr(companion.snapshot, "status") else "ACQUIRED", "reason": None})
        except Exception as exc:
            context_sources.append({"name": index_symbol, "status": "UNAVAILABLE", "reason": f"Provider acquisition failed ({type(exc).__name__})."})
    market_snapshot = index_snapshots.get("NIFTY")
    from app.services.research_sector_context import sector_memberships, completed_market_breadth
    sector_snapshot = None
    breadth = None
    db = getattr(supplemental_service, 'context_session', None)
    memberships = sector_memberships(db, value.symbol) if db is not None else []
    sector_reason = 'No shared sector-index membership is available.'
    if market_snapshot and memberships:
        try:
            companion = service.acquire(symbol=memberships[0].upper(), as_of=acquisition.snapshot.as_of, calendar=calendar)
            if not companion.snapshot.instrument.instrument_id.startswith('NSE_INDEX|'):
                raise ValueError('Sector did not resolve to an index')
            sector_snapshot = companion.snapshot
            sector_reason = None
        except Exception as exc:
            sector_reason = f'Sector acquisition unavailable ({type(exc).__name__}).'
    if market_snapshot and db is not None:
        breadth = completed_market_breadth(db, market_snapshot)
    official_events = acquire_official_events(acquisition.snapshot)
    context_sources.extend([
        {"name": "Official NSE filings", "status": official_events.status.value, "reason": official_events.reason},
        {"name": "Sector benchmark", "status": "ACQUIRED" if sector_snapshot else "UNAVAILABLE", "reason": sector_reason,
         "selected_index": memberships[0] if memberships else None, "candidate_memberships": memberships,
         "selection_rule": "Same sorted membership rule as GCD and stock profile; current membership, not a historical universe."},
        {"name": "Market breadth", "status": breadth.status.value if breadth else "UNAVAILABLE", "reason": breadth.reason if breadth else "Market snapshot unavailable."},
    ])
    report = build_canonical_research_report(
        ResearchOrchestrationRequest(
            snapshot=acquisition.snapshot,
            market_session_state=acquisition.market_session_state,
            delivery=supplemental.delivery,
            derivatives=supplemental.derivatives,
            seasonality_history=supplemental.seasonality,
            market_benchmark=BenchmarkSnapshot(kind=BenchmarkKind.MARKET, snapshot=market_snapshot) if market_snapshot else None,
            sector_benchmark=BenchmarkSnapshot(kind=BenchmarkKind.SECTOR, snapshot=sector_snapshot) if sector_snapshot else None,
            market_breadth=breadth,
            market_snapshot=market_snapshot,
            india_vix_snapshot=index_snapshots.get("INDIA VIX") if market_snapshot else None,
            exchange_calendar=calendar,
            corporate_events=official_events,
        )
    )
    report = CanonicalResearchReport.model_validate(_native_json(report.model_dump(mode="python")))
    execution_history = ReplayHistory(storage="UNAVAILABLE", note="Persistent paper history is unavailable for this response; no entry fill is assumed.")
    if db is not None:
        try:
            execution_history = observe_replays(db, report, acquisition.snapshot, observed_at=as_of)
        except Exception as exc:
            db.rollback()
            logging.getLogger(__name__).warning("Paper-plan persistence unavailable (%s)", type(exc).__name__)
            # Preserve the research response during migration/storage outages.
            # Never fall back to a volatile history presented as persistent.
            execution_history = ReplayHistory(storage="UNAVAILABLE", note="Saved paper-plan storage could not be updated. Existing observations are not replaced; retry after database health is restored.")
    return SymbolResearchResponse(
        report=report,
        supplemental=supplemental.response_view(),
        acquisitions=acquisition.acquisitions,
        charts=_chart_projection(acquisition.snapshot) if value.include_charts else (),
        comparison=_compare_engines(acquisition.snapshot, report) if value.include_comparison else None,
        context_sources=tuple(context_sources),
        historical_validation=_historical_validation(report, acquisition.snapshot),
        cash_session=acquisition.session_window,
        expected_daily_session=acquisition.expected_daily_session,
        execution_history=execution_history,
    )


@router.get("/paper-history", response_model=ReplayHistory)
def paper_history(
    symbol: str = Query(pattern=r"^[A-Z0-9&.-]+$", max_length=64),
    limit: int = Query(default=12, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ReplayHistory:
    """Read saved plans offline, without refreshing the provider or placing orders."""
    return load_replays(db, symbol, limit, offset)


@router.post("/symbol-report", response_model=SymbolResearchResponse)
def analyze_symbol_research(
    value: SymbolResearchRequest,
    service: ResearchSnapshotService = Depends(get_research_snapshot_service),
    supplemental_service: SupplementalResearchService = Depends(get_supplemental_research_service),
) -> SymbolResearchResponse:
    return _build_symbol_research(value, service, supplemental_service)


@router.post("/symbol-monitor", response_model=SymbolMonitorResponse)
def monitor_symbol_setup(
    value: SymbolResearchRequest,
    db: Session = Depends(get_db),
    service: ResearchSnapshotService = Depends(get_research_snapshot_service),
    supplemental_service: SupplementalResearchService = Depends(get_supplemental_research_service),
) -> SymbolMonitorResponse:
    """Refresh a symbol and persist only genuine setup-state transitions."""

    report = _build_symbol_research(value, service, supplemental_service)
    observation = build_monitor_observation(report.report, observed_at=datetime.now(tz=UTC))
    result = record_observation(db, observation)
    return SymbolMonitorResponse(
        monitor=result,
        recent_events=list_recent_events(db, value.symbol),
    )
