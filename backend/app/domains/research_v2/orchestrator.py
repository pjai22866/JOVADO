"""Deterministic composition for one canonical JOVADO Research report.

The orchestrator owns dependency order only.  It does not fetch provider data,
calculate trading setups, invent missing context, or contain market formulas.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.calendar import ExchangeCalendar
from app.domains.research_v2.candle_confirmation import (
    CandleConfirmationReport,
    analyze_candle_confirmation,
)
from app.domains.research_v2.candle_formations import (
    CandleFormationReport,
    analyze_candle_formations,
)
from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CanonicalMarketSnapshot,
    CompletionRatio,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    ProviderKind,
    SnapshotStatus,
    TIMEFRAME_ORDER,
)
from app.domains.research_v2.corporate_events import (
    CorporateEventReport,
    CorporateEventSeries,
    analyze_corporate_events,
)
from app.domains.research_v2.delivery_volume import (
    DeliverySeries,
    DeliveryVolumeReport,
    analyze_delivery_volume,
)
from app.domains.research_v2.fair_value_gaps import (
    FairValueGapReport,
    analyze_fair_value_gaps,
)
from app.domains.research_v2.fno_context import (
    FnoContextReport,
    FnoRawSeries,
    analyze_fno_context,
)
from app.domains.research_v2.liquidity import LiquidityReport, analyze_liquidity
from app.domains.research_v2.market_regime import (
    BreadthSeries,
    MarketRegimeReport,
    analyze_market_regime,
)
from app.domains.research_v2.market_structure import (
    MarketStructureReport,
    analyze_market_structure,
)
from app.domains.research_v2.order_blocks import (
    OrderBlockReport,
    analyze_order_blocks,
)
from app.domains.research_v2.relative_strength import (
    BenchmarkSnapshot,
    RelativeStrengthReport,
    analyze_relative_strength,
)
from app.domains.research_v2.rsi_momentum import (
    RsiMomentumReport,
    analyze_rsi_momentum,
)
from app.domains.research_v2.seasonality import (
    SeasonalityReport,
    SeasonalitySeries,
    analyze_seasonality,
)
from app.domains.research_v2.support_resistance import (
    SupportResistanceReport,
    analyze_support_resistance,
)
from app.domains.research_v2.trend import TrendReport, analyze_trend
from app.domains.research_v2.velocity import VelocityReport, analyze_velocity
from app.domains.research_v2.versions import (
    CORPORATE_EVENT_ENGINE_VERSION,
    FNO_CONTEXT_ENGINE_VERSION,
    MARKET_REGIME_ENGINE_VERSION,
    RELATIVE_STRENGTH_ENGINE_VERSION,
    RESEARCH_ORCHESTRATOR_VERSION,
    RESEARCH_REPORT_SCHEMA_VERSION,
    SEASONALITY_ENGINE_VERSION,
)
from app.domains.research_v2.volatility_risk import (
    RiskScenario,
    VolatilityRiskReport,
    analyze_volatility_risk,
)


class MarketSessionState(StrEnum):
    PRE_OPEN = "PRE_OPEN"
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    HOLIDAY = "HOLIDAY"
    UNKNOWN = "UNKNOWN"


class ResearchSectionName(StrEnum):
    TREND = "TREND"
    RSI_MOMENTUM = "RSI_MOMENTUM"
    VELOCITY = "VELOCITY"
    MARKET_STRUCTURE = "MARKET_STRUCTURE"
    SUPPORT_RESISTANCE = "SUPPORT_RESISTANCE"
    LIQUIDITY = "LIQUIDITY"
    FAIR_VALUE_GAPS = "FAIR_VALUE_GAPS"
    ORDER_BLOCKS = "ORDER_BLOCKS"
    CANDLE_FORMATIONS = "CANDLE_FORMATIONS"
    CANDLE_CONFIRMATION = "CANDLE_CONFIRMATION"
    DELIVERY_VOLUME = "DELIVERY_VOLUME"
    VOLATILITY_RISK = "VOLATILITY_RISK"
    RELATIVE_STRENGTH = "RELATIVE_STRENGTH"
    MARKET_REGIME = "MARKET_REGIME"
    FNO_CONTEXT = "FNO_CONTEXT"
    SEASONALITY = "SEASONALITY"
    CORPORATE_EVENTS = "CORPORATE_EVENTS"


SECTION_ORDER: tuple[ResearchSectionName, ...] = tuple(ResearchSectionName)


class SectionCoverage(StrEnum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    UNAVAILABLE = "UNAVAILABLE"
    NOT_PROVIDED = "NOT_PROVIDED"


class TradeSetupState(StrEnum):
    LOCKED = "LOCKED"


class TimeframeCoverage(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    confirmed_candles: int = Field(ge=0)
    confirmed_through: datetime | None = None
    has_developing_candle: bool
    developing_completion_ratio: CompletionRatio | None = None
    provider: ProviderKind | None = None
    retrieved_at: datetime | None = None
    adjustment_mode: AdjustmentMode | None = None
    reason: str | None = None
    quality_flags: tuple[str, ...] = ()


class ResearchSectionSummary(ContractModel):
    name: ResearchSectionName
    coverage: SectionCoverage
    report_status: str | None = None
    report_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    engine_version: str
    reason: str | None = None
    quality_flags: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_availability(self) -> ResearchSectionSummary:
        if self.coverage == SectionCoverage.NOT_PROVIDED:
            if self.report_id is not None or self.report_status is not None:
                raise ValueError("NOT_PROVIDED section cannot reference a report")
            if self.reason is None:
                raise ValueError("NOT_PROVIDED section requires a reason")
        elif self.report_id is None or self.report_status is None:
            raise ValueError("computed section requires report ID and report status")
        return self


class ResearchReports(ContractModel):
    trend: TrendReport
    rsi_momentum: RsiMomentumReport
    velocity: VelocityReport
    market_structure: MarketStructureReport
    support_resistance: SupportResistanceReport
    liquidity: LiquidityReport
    fair_value_gaps: FairValueGapReport
    order_blocks: OrderBlockReport
    candle_formations: CandleFormationReport
    candle_confirmation: CandleConfirmationReport
    delivery_volume: DeliveryVolumeReport
    volatility_risk: VolatilityRiskReport
    relative_strength: RelativeStrengthReport | None = None
    market_regime: MarketRegimeReport | None = None
    fno_context: FnoContextReport | None = None
    seasonality: SeasonalityReport | None = None
    corporate_events: CorporateEventReport | None = None


class TradeSetupGate(ContractModel):
    state: TradeSetupState = TradeSetupState.LOCKED
    reason: str = (
        "Trade Setup remains locked until the user's strategy rules and the "
        "readiness contract are approved."
    )
    trade_authorization: Literal[False] = False


class ResearchOrchestrationRequest(ContractModel):
    snapshot: CanonicalMarketSnapshot
    market_session_state: MarketSessionState = MarketSessionState.UNKNOWN
    delivery: DeliverySeries | None = None
    market_benchmark: BenchmarkSnapshot | None = None
    sector_benchmark: BenchmarkSnapshot | None = None
    market_snapshot: CanonicalMarketSnapshot | None = None
    market_breadth: BreadthSeries | None = None
    india_vix_snapshot: CanonicalMarketSnapshot | None = None
    derivatives: FnoRawSeries | None = None
    seasonality_history: SeasonalitySeries | None = None
    volatility_scenarios: tuple[RiskScenario, ...] = ()
    exchange_calendar: ExchangeCalendar | None = None
    corporate_events: CorporateEventSeries | None = None

    @model_validator(mode="after")
    def validate_context_alignment(self) -> ResearchOrchestrationRequest:
        target = self.snapshot
        companion_snapshots: list[tuple[str, CanonicalMarketSnapshot]] = []
        if self.market_benchmark is not None:
            companion_snapshots.append(("market_benchmark", self.market_benchmark.snapshot))
        if self.sector_benchmark is not None:
            companion_snapshots.append(("sector_benchmark", self.sector_benchmark.snapshot))
        if self.market_snapshot is not None:
            companion_snapshots.append(("market_snapshot", self.market_snapshot))
        if self.india_vix_snapshot is not None:
            companion_snapshots.append(("india_vix_snapshot", self.india_vix_snapshot))
        for name, companion in companion_snapshots:
            if companion.as_of != target.as_of:
                raise ValueError(f"{name} must use the canonical target as_of")
            if companion.market_timezone != target.market_timezone:
                raise ValueError(f"{name} must use the canonical target market timezone")

        if self.sector_benchmark is not None and self.market_benchmark is None:
            raise ValueError("sector_benchmark requires market_benchmark")
        if self.market_snapshot is not None:
            if self.market_snapshot.instrument.instrument_id == target.instrument.instrument_id:
                raise ValueError("market_snapshot must be a market index, not the target stock")
        elif self.market_breadth is not None or self.india_vix_snapshot is not None:
            raise ValueError("market breadth and India VIX require market_snapshot")

        paired_events = (self.exchange_calendar is not None, self.corporate_events is not None)
        if paired_events[0] != paired_events[1]:
            raise ValueError("exchange_calendar and corporate_events must be supplied together")
        return self


class CanonicalResearchReport(ContractModel):
    schema_version: str = RESEARCH_REPORT_SCHEMA_VERSION
    orchestrator_version: str = RESEARCH_ORCHESTRATOR_VERSION
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    exchange_session_date: date
    market_session_state: MarketSessionState
    core_status: SnapshotStatus
    timeframe_coverage: tuple[TimeframeCoverage, ...]
    sections: tuple[ResearchSectionSummary, ...]
    reports: ResearchReports
    trade_setup: TradeSetupGate = Field(default_factory=TradeSetupGate)
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report_lineage(self) -> CanonicalResearchReport:
        if tuple(item.timeframe for item in self.timeframe_coverage) != TIMEFRAME_ORDER:
            raise ValueError("timeframe coverage must use canonical timeframe order")
        if tuple(item.name for item in self.sections) != SECTION_ORDER:
            raise ValueError("sections must use canonical Research order")

        reports = self.reports
        target_reports = (
            reports.trend,
            reports.rsi_momentum,
            reports.velocity,
            reports.market_structure,
            reports.support_resistance,
            reports.liquidity,
            reports.fair_value_gaps,
            reports.order_blocks,
            reports.candle_formations,
            reports.candle_confirmation,
            reports.delivery_volume,
            reports.volatility_risk,
        )
        optional_target_reports = (
            reports.relative_strength,
            reports.fno_context,
            reports.seasonality,
            reports.corporate_events,
        )
        if any(report.snapshot_id != self.snapshot_id for report in target_reports):
            raise ValueError("every core report must belong to the canonical target snapshot")
        if any(
            report is not None and report.snapshot_id != self.snapshot_id
            for report in optional_target_reports
        ):
            raise ValueError("every target context report must belong to the canonical target snapshot")

        structure = reports.market_structure
        levels = reports.support_resistance
        liquidity = reports.liquidity
        fvgs = reports.fair_value_gaps
        blocks = reports.order_blocks
        confirmation = reports.candle_confirmation
        if levels.structure_report_id != structure.report_id:
            raise ValueError("support/resistance lineage does not match market structure")
        if (
            liquidity.structure_report_id != structure.report_id
            or liquidity.level_report_id != levels.report_id
        ):
            raise ValueError("liquidity lineage does not match structure and levels")
        if (
            blocks.structure_report_id != structure.report_id
            or blocks.fvg_report_id != fvgs.report_id
            or blocks.liquidity_report_id != liquidity.report_id
        ):
            raise ValueError("order-block lineage does not match its dependencies")
        expected_confirmation_ids = (
            reports.candle_formations.report_id,
            structure.report_id,
            levels.report_id,
            liquidity.report_id,
            fvgs.report_id,
            blocks.report_id,
        )
        observed_confirmation_ids = (
            confirmation.formation_report_id,
            confirmation.structure_report_id,
            confirmation.level_report_id,
            confirmation.liquidity_report_id,
            confirmation.fvg_report_id,
            confirmation.order_block_report_id,
        )
        if observed_confirmation_ids != expected_confirmation_ids:
            raise ValueError("candle-confirmation lineage does not match its dependencies")
        if reports.delivery_volume.structure_report_id != structure.report_id:
            raise ValueError("delivery/volume lineage does not match market structure")
        if (
            reports.relative_strength is not None
            and reports.relative_strength.structure_report_id != structure.report_id
        ):
            raise ValueError("relative-strength lineage does not match market structure")
        return self


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _coverage(status: SnapshotStatus | DataStatus) -> SectionCoverage:
    if status in (SnapshotStatus.COMPLETE, DataStatus.READY):
        return SectionCoverage.COMPLETE
    if status in (
        SnapshotStatus.PARTIAL,
        DataStatus.STALE,
        DataStatus.INSUFFICIENT_DATA,
    ):
        return SectionCoverage.PARTIAL
    return SectionCoverage.UNAVAILABLE


def _summary(name: ResearchSectionName, report: object) -> ResearchSectionSummary:
    status = getattr(report, "status")
    flags = tuple(getattr(report, "quality_flags", ()))
    reason = getattr(report, "reason", None)
    coverage = _coverage(status)
    missing_context_flags = tuple(
        flag
        for flag in flags
        if any(
            marker in flag.lower()
            for marker in ("unavailable", "missing", "insufficient", "stale")
        )
    )
    if coverage == SectionCoverage.COMPLETE and missing_context_flags:
        coverage = SectionCoverage.PARTIAL
        reason = "computed report is available, but supplemental context is incomplete"
    if coverage != SectionCoverage.COMPLETE and reason is None:
        reason = flags[0] if flags else "section has incomplete canonical coverage"
    return ResearchSectionSummary(
        name=name,
        coverage=coverage,
        report_status=status.value,
        report_id=getattr(report, "report_id"),
        engine_version=getattr(report, "engine_version"),
        reason=reason,
        quality_flags=flags,
    )


def _missing(
    name: ResearchSectionName,
    engine_version: str,
    reason: str,
) -> ResearchSectionSummary:
    return ResearchSectionSummary(
        name=name,
        coverage=SectionCoverage.NOT_PROVIDED,
        engine_version=engine_version,
        reason=reason,
    )


def _timeframe_coverage(snapshot: CanonicalMarketSnapshot) -> tuple[TimeframeCoverage, ...]:
    return tuple(
        TimeframeCoverage(
            timeframe=frame.timeframe,
            status=frame.status,
            confirmed_candles=len(frame.confirmed_candles),
            confirmed_through=frame.confirmed_through,
            has_developing_candle=frame.developing_candle is not None,
            developing_completion_ratio=frame.completion_ratio,
            provider=frame.source.provider if frame.source is not None else None,
            retrieved_at=frame.source.retrieved_at if frame.source is not None else None,
            adjustment_mode=(
                frame.source.adjustment_mode if frame.source is not None else None
            ),
            reason=frame.reason,
            quality_flags=frame.quality_flags,
        )
        for frame in snapshot.timeframes
    )


def build_canonical_research_report(
    request: ResearchOrchestrationRequest,
) -> CanonicalResearchReport:
    """Compose every available Research v2 module over one frozen snapshot."""

    snapshot = request.snapshot

    # Independent evidence first.
    trend = analyze_trend(snapshot)
    rsi_momentum = analyze_rsi_momentum(snapshot)
    velocity = analyze_velocity(snapshot)
    structure = analyze_market_structure(snapshot)
    formations = analyze_candle_formations(snapshot)
    fvgs = analyze_fair_value_gaps(snapshot)
    volatility_risk = analyze_volatility_risk(snapshot, request.volatility_scenarios)

    # Explicit dependency chain.  Supplying the reports prevents hidden recomputation.
    levels = analyze_support_resistance(snapshot, structure=structure)
    liquidity = analyze_liquidity(snapshot, structure=structure, levels=levels)
    order_blocks = analyze_order_blocks(
        snapshot,
        structure=structure,
        fvgs=fvgs,
        liquidity=liquidity,
    )
    candle_confirmation = analyze_candle_confirmation(
        snapshot,
        formations=formations,
        structure=structure,
        levels=levels,
        liquidity=liquidity,
        fvgs=fvgs,
        order_blocks=order_blocks,
    )
    delivery_volume = analyze_delivery_volume(
        snapshot,
        request.delivery,
        structure=structure,
    )

    relative_strength = None
    if request.market_benchmark is not None:
        relative_strength = analyze_relative_strength(
            snapshot,
            request.market_benchmark,
            request.sector_benchmark,
            structure=structure,
        )

    market_regime = None
    if request.market_snapshot is not None:
        market_regime = analyze_market_regime(
            request.market_snapshot,
            request.market_breadth,
            request.india_vix_snapshot,
        )

    fno_context = None
    if request.derivatives is not None:
        fno_context = analyze_fno_context(snapshot, request.derivatives)

    seasonality = None
    if request.seasonality_history is not None:
        seasonality = analyze_seasonality(snapshot, request.seasonality_history)

    corporate_events = None
    if request.exchange_calendar is not None and request.corporate_events is not None:
        corporate_events = analyze_corporate_events(
            snapshot,
            request.exchange_calendar,
            request.corporate_events,
        )

    reports = ResearchReports(
        trend=trend,
        rsi_momentum=rsi_momentum,
        velocity=velocity,
        market_structure=structure,
        support_resistance=levels,
        liquidity=liquidity,
        fair_value_gaps=fvgs,
        order_blocks=order_blocks,
        candle_formations=formations,
        candle_confirmation=candle_confirmation,
        delivery_volume=delivery_volume,
        volatility_risk=volatility_risk,
        relative_strength=relative_strength,
        market_regime=market_regime,
        fno_context=fno_context,
        seasonality=seasonality,
        corporate_events=corporate_events,
    )

    summaries = (
        _summary(ResearchSectionName.TREND, trend),
        _summary(ResearchSectionName.RSI_MOMENTUM, rsi_momentum),
        _summary(ResearchSectionName.VELOCITY, velocity),
        _summary(ResearchSectionName.MARKET_STRUCTURE, structure),
        _summary(ResearchSectionName.SUPPORT_RESISTANCE, levels),
        _summary(ResearchSectionName.LIQUIDITY, liquidity),
        _summary(ResearchSectionName.FAIR_VALUE_GAPS, fvgs),
        _summary(ResearchSectionName.ORDER_BLOCKS, order_blocks),
        _summary(ResearchSectionName.CANDLE_FORMATIONS, formations),
        _summary(ResearchSectionName.CANDLE_CONFIRMATION, candle_confirmation),
        _summary(ResearchSectionName.DELIVERY_VOLUME, delivery_volume),
        _summary(ResearchSectionName.VOLATILITY_RISK, volatility_risk),
        _summary(ResearchSectionName.RELATIVE_STRENGTH, relative_strength)
        if relative_strength is not None
        else _missing(
            ResearchSectionName.RELATIVE_STRENGTH,
            RELATIVE_STRENGTH_ENGINE_VERSION,
            "market benchmark was not supplied",
        ),
        _summary(ResearchSectionName.MARKET_REGIME, market_regime)
        if market_regime is not None
        else _missing(
            ResearchSectionName.MARKET_REGIME,
            MARKET_REGIME_ENGINE_VERSION,
            "canonical market-index snapshot was not supplied",
        ),
        _summary(ResearchSectionName.FNO_CONTEXT, fno_context)
        if fno_context is not None
        else _missing(
            ResearchSectionName.FNO_CONTEXT,
            FNO_CONTEXT_ENGINE_VERSION,
            "F&O eligibility and raw derivatives series were not supplied",
        ),
        _summary(ResearchSectionName.SEASONALITY, seasonality)
        if seasonality is not None
        else _missing(
            ResearchSectionName.SEASONALITY,
            SEASONALITY_ENGINE_VERSION,
            "confirmed monthly-return history was not supplied",
        ),
        _summary(ResearchSectionName.CORPORATE_EVENTS, corporate_events)
        if corporate_events is not None
        else _missing(
            ResearchSectionName.CORPORATE_EVENTS,
            CORPORATE_EVENT_ENGINE_VERSION,
            "official corporate-event series and exchange calendar were not supplied",
        ),
    )

    quality_flags: list[str] = []
    if request.market_session_state == MarketSessionState.UNKNOWN:
        quality_flags.append("market_session_state:unknown")
    missing_sections = tuple(
        item.name.value
        for item in summaries
        if item.coverage == SectionCoverage.NOT_PROVIDED
    )
    if missing_sections:
        quality_flags.append("supplemental_context_missing:" + ",".join(missing_sections))
    if snapshot.status != SnapshotStatus.COMPLETE:
        quality_flags.append(f"canonical_snapshot:{snapshot.status.value.lower()}")

    report_id = _stable_id(
        RESEARCH_ORCHESTRATOR_VERSION,
        snapshot.snapshot_id,
        request.market_session_state.value,
        *(item.report_id or f"missing:{item.name.value}" for item in summaries),
    )
    return CanonicalResearchReport(
        report_id=report_id,
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        exchange_session_date=snapshot.exchange_session_date,
        market_session_state=request.market_session_state,
        core_status=snapshot.status,
        timeframe_coverage=_timeframe_coverage(snapshot),
        sections=summaries,
        reports=reports,
        quality_flags=tuple(quality_flags),
    )
