from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ContractModel(BaseModel):
    """Strict immutable base for every analysis boundary object."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class Timeframe(StrEnum):
    MONTHLY = "M"
    WEEKLY = "W"
    DAILY = "D"
    HOURLY = "1H"
    FIFTEEN_MINUTES = "15m"


TIMEFRAME_ORDER: tuple[Timeframe, ...] = (
    Timeframe.MONTHLY,
    Timeframe.WEEKLY,
    Timeframe.DAILY,
    Timeframe.HOURLY,
    Timeframe.FIFTEEN_MINUTES,
)
INTRADAY_TIMEFRAMES = frozenset({Timeframe.HOURLY, Timeframe.FIFTEEN_MINUTES})


class ProviderKind(StrEnum):
    UPSTOX = "upstox"
    QUANTORA_DB = "quantora_db"
    NSE = "nse"
    YAHOO = "yahoo"


class ProviderRole(StrEnum):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    FALLBACK = "fallback"
    ENRICHMENT = "enrichment"


class SeriesStatus(StrEnum):
    READY = "ready"
    UNAVAILABLE = "unavailable"
    STALE = "stale"
    INVALID = "invalid"


class AdjustmentMode(StrEnum):
    RAW = "raw"
    SPLIT_ADJUSTED = "split_adjusted"
    TOTAL_RETURN = "total_return"
    UNKNOWN = "unknown"


class ReportStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


class EvidenceStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"


class TrendState(StrEnum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    SIDEWAYS = "sideways"
    INSUFFICIENT = "insufficient"


class StructureState(StrEnum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    MIXED = "mixed"
    INSUFFICIENT = "insufficient"


class TradeAction(StrEnum):
    WAIT = "WAIT"
    NO_TRADE = "NO_TRADE"
    UNAVAILABLE = "UNAVAILABLE"


PositiveDecimal = Annotated[Decimal, Field(gt=0)]
NonNegativeInt = Annotated[int, Field(ge=0)]


def _is_aware(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() is not None


class InstrumentRef(ContractModel):
    instrument_id: str = Field(min_length=1, max_length=128)
    symbol: str = Field(min_length=1, max_length=64)
    exchange: str = Field(default="NSE", min_length=1, max_length=32)
    instrument_type: str = Field(default="equity", min_length=1, max_length=32)


class CanonicalCandle(ContractModel):
    timeframe: Timeframe
    ts: datetime | None = None
    trading_date: date | None = None
    closed_at: datetime
    open: PositiveDecimal
    high: PositiveDecimal
    low: PositiveDecimal
    close: PositiveDecimal
    volume: NonNegativeInt | None = None
    open_interest: NonNegativeInt | None = None
    is_closed: bool

    @model_validator(mode="after")
    def validate_candle(self) -> CanonicalCandle:
        if not _is_aware(self.closed_at):
            raise ValueError("closed_at must include a timezone")
        if self.timeframe in INTRADAY_TIMEFRAMES:
            if self.ts is None or not _is_aware(self.ts):
                raise ValueError("intraday candles require a timezone-aware ts")
        elif self.trading_date is None:
            raise ValueError("daily and higher candles require trading_date")
        if self.ts is not None and not _is_aware(self.ts):
            raise ValueError("ts must include a timezone when supplied")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("high must be greater than or equal to open, close, and low")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("low must be less than or equal to open, close, and high")
        return self


class SessionObservation(ContractModel):
    """Raw provider evidence excluded from continuous-session calculations."""

    provider_timestamp: datetime
    phase: str
    raw_row: tuple[str | int | float | None, ...]


class SessionWindowMetadata(ContractModel):
    trading_date: date
    opens_at: datetime
    continuous_close: datetime
    daily_final_at: datetime
    cas_eligible: bool | None
    policy_version: str
    membership_source: str


class CandleSeries(ContractModel):
    timeframe: Timeframe
    status: SeriesStatus
    provider: ProviderKind | None = None
    provider_symbol: str | None = None
    retrieved_at: datetime | None = None
    latest_closed_at: datetime | None = None
    adjustment_mode: AdjustmentMode = AdjustmentMode.UNKNOWN
    candles: tuple[CanonicalCandle, ...] = ()
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    session_observations: tuple[SessionObservation, ...] = ()
    session_window: SessionWindowMetadata | None = None

    @model_validator(mode="after")
    def validate_series(self) -> CandleSeries:
        if self.retrieved_at is not None and not _is_aware(self.retrieved_at):
            raise ValueError("retrieved_at must include a timezone")
        if self.latest_closed_at is not None and not _is_aware(self.latest_closed_at):
            raise ValueError("latest_closed_at must include a timezone")
        if any(candle.timeframe != self.timeframe for candle in self.candles):
            raise ValueError("every candle must match the series timeframe")
        if any(not candle.is_closed for candle in self.candles):
            raise ValueError("analysis series may contain closed candles only")
        closed_times = [candle.closed_at for candle in self.candles]
        if closed_times != sorted(closed_times) or len(set(closed_times)) != len(closed_times):
            raise ValueError("candles must be unique and sorted by closed_at")
        if self.status == SeriesStatus.READY:
            if self.provider is None or self.retrieved_at is None or not self.candles:
                raise ValueError("ready series require provider, retrieved_at, and candles")
            if self.latest_closed_at != self.candles[-1].closed_at:
                raise ValueError("latest_closed_at must match the final candle")
            if self.retrieved_at < self.latest_closed_at:
                raise ValueError("retrieved_at cannot predate the latest closed candle")
        return self


class FrozenAnalysisInput(ContractModel):
    instrument: InstrumentRef
    as_of: datetime
    provider_policy_version: str = Field(min_length=1)
    series: tuple[CandleSeries, ...]

    @model_validator(mode="after")
    def validate_bundle(self) -> FrozenAnalysisInput:
        if not _is_aware(self.as_of):
            raise ValueError("as_of must include a timezone")
        observed = tuple(item.timeframe for item in self.series)
        if len(set(observed)) != len(observed):
            raise ValueError("one series per timeframe is required")
        if set(observed) != set(TIMEFRAME_ORDER):
            raise ValueError("the frozen input must declare M, W, D, 1H, and 15m")
        for item in self.series:
            if item.latest_closed_at is not None and item.latest_closed_at > self.as_of:
                raise ValueError("a series cannot include candles closed after as_of")
        return self


class MarketDataRequest(ContractModel):
    instrument: InstrumentRef
    timeframe: Timeframe
    as_of: datetime
    minimum_bars: int = Field(ge=1)
    require_closed: bool = True

    @model_validator(mode="after")
    def validate_as_of(self) -> MarketDataRequest:
        if not _is_aware(self.as_of):
            raise ValueError("as_of must include a timezone")
        if not self.require_closed:
            raise ValueError("Chart Intelligence requires closed candles")
        return self


class ProviderAttempt(ContractModel):
    provider: ProviderKind
    role: ProviderRole
    status: SeriesStatus
    reason: str


class GatewayResult(ContractModel):
    series: CandleSeries
    attempts: tuple[ProviderAttempt, ...]


class EvidenceItem(ContractModel):
    evidence_id: str
    timeframe: Timeframe
    category: str
    status: EvidenceStatus
    summary: str
    values: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class TrendAssessment(ContractModel):
    state: TrendState
    basis: str
    last_close: Decimal | None = None
    short_average: Decimal | None = None
    long_average: Decimal | None = None
    short_slope: Decimal | None = None


class SwingPoint(ContractModel):
    price: Decimal
    closed_at: datetime


class StructureAssessment(ContractModel):
    state: StructureState
    basis: str
    latest_swing_high: SwingPoint | None = None
    previous_swing_high: SwingPoint | None = None
    latest_swing_low: SwingPoint | None = None
    previous_swing_low: SwingPoint | None = None


class TimeframeAnalysis(ContractModel):
    timeframe: Timeframe
    data_status: SeriesStatus
    candle_count: int
    latest_closed_at: datetime | None
    trend: TrendAssessment
    structure: StructureAssessment
    evidence_ids: tuple[str, ...]


class LineageRecord(ContractModel):
    timeframe: Timeframe
    provider: ProviderKind | None
    provider_symbol: str | None
    data_status: SeriesStatus
    retrieved_at: datetime | None
    latest_closed_at: datetime | None
    adjustment_mode: AdjustmentMode
    candle_count: int
    quality_flags: tuple[str, ...]


class TradeMap(ContractModel):
    action: TradeAction
    reason: str
    required_next_conditions: tuple[str, ...]
    entry: Decimal | None = None
    stop_or_invalidation: Decimal | None = None
    targets: tuple[Decimal, ...] = ()
    risk_reward: Decimal | None = None


class AnalysisReport(ContractModel):
    run_id: UUID
    report_status: ReportStatus
    instrument: InstrumentRef
    analysis_as_of: datetime
    generated_at: datetime
    input_fingerprint: str
    engine_version: str
    rule_version: str
    provider_policy_version: str
    timeframes: tuple[TimeframeAnalysis, ...]
    trade_map: TradeMap
    evidence: tuple[EvidenceItem, ...]
    lineage: tuple[LineageRecord, ...]
    warnings: tuple[str, ...]
