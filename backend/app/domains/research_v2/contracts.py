from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
import json
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domains.research_v2.versions import SNAPSHOT_SCHEMA_VERSION


class ContractModel(BaseModel):
    """Strict, immutable base for all clean-room analysis boundaries."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class MarketTimeframe(StrEnum):
    MONTHLY = "M"
    WEEKLY = "W"
    DAILY = "D"
    HOURLY = "1H"
    FIFTEEN_MINUTES = "15m"


TIMEFRAME_ORDER: tuple[MarketTimeframe, ...] = (
    MarketTimeframe.MONTHLY,
    MarketTimeframe.WEEKLY,
    MarketTimeframe.DAILY,
    MarketTimeframe.HOURLY,
    MarketTimeframe.FIFTEEN_MINUTES,
)


class CandleState(StrEnum):
    CONFIRMED = "CONFIRMED"
    DEVELOPING = "DEVELOPING"


class DataStatus(StrEnum):
    READY = "READY"
    STALE = "STALE"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    UNAVAILABLE = "UNAVAILABLE"
    INVALID = "INVALID"


class SnapshotStatus(StrEnum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    UNAVAILABLE = "UNAVAILABLE"


class ProviderKind(StrEnum):
    UPSTOX = "UPSTOX"
    POSTGRESQL = "POSTGRESQL"
    NSE = "NSE"
    YAHOO = "YAHOO"
    IMPORTED = "IMPORTED"


class AdjustmentMode(StrEnum):
    RAW = "RAW"
    SPLIT_ADJUSTED = "SPLIT_ADJUSTED"
    TOTAL_RETURN = "TOTAL_RETURN"
    UNKNOWN = "UNKNOWN"


PositiveDecimal = Annotated[Decimal, Field(gt=0)]
NonNegativeInt = Annotated[int, Field(ge=0)]
CompletionRatio = Annotated[Decimal, Field(ge=0, le=1)]


def _is_aware(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() is not None


class ProviderInstrumentRef(ContractModel):
    provider: ProviderKind
    instrument_key: str = Field(min_length=1, max_length=256)
    trading_symbol: str | None = Field(default=None, max_length=128)


class CanonicalInstrument(ContractModel):
    """Stable security identity, independent of a display-symbol rename."""

    instrument_id: str = Field(min_length=1, max_length=256)
    exchange: str = Field(default="NSE", min_length=1, max_length=32)
    segment: str = Field(default="NSE_EQ", min_length=1, max_length=32)
    trading_symbol: str = Field(min_length=1, max_length=128)
    isin: str | None = Field(default=None, pattern=r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
    provider_refs: tuple[ProviderInstrumentRef, ...] = ()

    @field_validator("exchange", "segment", "trading_symbol", "isin")
    @classmethod
    def normalize_uppercase(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else value

    @model_validator(mode="after")
    def validate_provider_refs(self) -> CanonicalInstrument:
        providers = tuple(ref.provider for ref in self.provider_refs)
        if len(providers) != len(set(providers)):
            raise ValueError("only one instrument reference per provider is allowed")
        return self


class MarketDataSource(ContractModel):
    provider: ProviderKind
    provider_instrument_key: str = Field(min_length=1, max_length=256)
    retrieved_at: datetime
    adjustment_mode: AdjustmentMode = AdjustmentMode.UNKNOWN

    @field_validator("retrieved_at")
    @classmethod
    def require_aware_retrieval_time(cls, value: datetime) -> datetime:
        if not _is_aware(value):
            raise ValueError("retrieved_at must include a timezone")
        return value


class CanonicalCandle(ContractModel):
    """One provider-normalized observation with an explicit finality state."""

    candle_id: str = Field(min_length=1, max_length=512)
    timeframe: MarketTimeframe
    state: CandleState
    start_at: datetime
    end_at: datetime
    observed_at: datetime
    provider_timestamp: datetime | None = None
    trading_date: date
    open: PositiveDecimal
    high: PositiveDecimal
    low: PositiveDecimal
    close: PositiveDecimal
    volume: NonNegativeInt | None = None
    open_interest: NonNegativeInt | None = None
    completion_ratio: CompletionRatio | None = None

    @model_validator(mode="after")
    def validate_candle(self) -> CanonicalCandle:
        for field_name in ("start_at", "end_at", "observed_at"):
            if not _is_aware(getattr(self, field_name)):
                raise ValueError(f"{field_name} must include a timezone")
        if self.provider_timestamp is not None and not _is_aware(self.provider_timestamp):
            raise ValueError("provider_timestamp must include a timezone")
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        if self.observed_at < self.start_at:
            raise ValueError("observed_at cannot predate start_at")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("high must be greater than or equal to open, close, and low")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("low must be less than or equal to open, close, and high")
        if self.state == CandleState.CONFIRMED:
            if self.completion_ratio != Decimal("1"):
                raise ValueError("confirmed candles require completion_ratio=1")
            if self.observed_at < self.end_at:
                raise ValueError("a confirmed candle cannot be observed before its end")
        return self


class TimeframeSnapshot(ContractModel):
    """Confirmed Anchor plus the optional, separately labelled Developing Pulse."""

    timeframe: MarketTimeframe
    status: DataStatus
    source: MarketDataSource | None = None
    confirmed_candles: tuple[CanonicalCandle, ...] = ()
    confirmed_through: datetime | None = None
    developing_candle: CanonicalCandle | None = None
    completion_ratio: CompletionRatio | None = None
    sessions_elapsed: NonNegativeInt | None = None
    expected_sessions: NonNegativeInt | None = None
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None

    @model_validator(mode="after")
    def validate_timeframe_snapshot(self) -> TimeframeSnapshot:
        if self.confirmed_through is not None and not _is_aware(self.confirmed_through):
            raise ValueError("confirmed_through must include a timezone")
        if any(candle.timeframe != self.timeframe for candle in self.confirmed_candles):
            raise ValueError("every confirmed candle must match the snapshot timeframe")
        if any(candle.state != CandleState.CONFIRMED for candle in self.confirmed_candles):
            raise ValueError("confirmed_candles may contain CONFIRMED candles only")

        ends = tuple(candle.end_at for candle in self.confirmed_candles)
        candle_ids = tuple(candle.candle_id for candle in self.confirmed_candles)
        if ends != tuple(sorted(ends)) or len(ends) != len(set(ends)):
            raise ValueError("confirmed candles must be unique and sorted by end_at")
        if len(candle_ids) != len(set(candle_ids)):
            raise ValueError("confirmed candle IDs must be unique")
        if self.confirmed_candles and self.confirmed_through != ends[-1]:
            raise ValueError("confirmed_through must equal the final confirmed candle end")
        if not self.confirmed_candles and self.confirmed_through is not None:
            raise ValueError("confirmed_through requires at least one confirmed candle")

        if self.developing_candle is None:
            if self.completion_ratio is not None:
                raise ValueError("completion_ratio requires a developing candle")
        else:
            if self.developing_candle.timeframe != self.timeframe:
                raise ValueError("developing candle must match the snapshot timeframe")
            if self.developing_candle.state != CandleState.DEVELOPING:
                raise ValueError("developing_candle must have DEVELOPING state")
            if self.completion_ratio != self.developing_candle.completion_ratio:
                raise ValueError("completion_ratio must match the developing candle")
            if self.confirmed_through is not None and self.developing_candle.start_at < self.confirmed_through:
                raise ValueError("developing candle cannot overlap confirmed history")

        if (self.sessions_elapsed is None) != (self.expected_sessions is None):
            raise ValueError("sessions_elapsed and expected_sessions must be supplied together")
        if (
            self.sessions_elapsed is not None
            and self.expected_sessions is not None
            and self.sessions_elapsed > self.expected_sessions
        ):
            raise ValueError("sessions_elapsed cannot exceed expected_sessions")

        if self.status == DataStatus.READY:
            if self.source is None or not self.confirmed_candles:
                raise ValueError("READY timeframe requires source and confirmed candles")
            if self.reason is not None:
                raise ValueError("READY timeframe cannot carry an unavailable reason")
        elif self.reason is None:
            raise ValueError("non-READY timeframe requires a reason")

        if (self.confirmed_candles or self.developing_candle is not None) and self.source is None:
            raise ValueError("timeframe data requires a source")
        return self


class SnapshotCore(ContractModel):
    schema_version: str = Field(default=SNAPSHOT_SCHEMA_VERSION, min_length=1)
    instrument: CanonicalInstrument
    as_of: datetime
    exchange_session_date: date
    market_timezone: str = Field(default="Asia/Kolkata", min_length=1)
    provider_policy_version: str = Field(min_length=1)
    status: SnapshotStatus
    timeframes: tuple[TimeframeSnapshot, ...]

    @model_validator(mode="after")
    def validate_snapshot_core(self) -> SnapshotCore:
        if not _is_aware(self.as_of):
            raise ValueError("as_of must include a timezone")
        try:
            market_zone = ZoneInfo(self.market_timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("market_timezone must be a valid IANA timezone") from exc
        if self.exchange_session_date > self.as_of.astimezone(market_zone).date():
            raise ValueError("exchange_session_date cannot be after the as_of market date")

        observed_order = tuple(frame.timeframe for frame in self.timeframes)
        if observed_order != TIMEFRAME_ORDER:
            raise ValueError("timeframes must contain exactly M, W, D, 1H, and 15m in canonical order")

        ready_count = sum(frame.status == DataStatus.READY for frame in self.timeframes)
        expected_status = (
            SnapshotStatus.COMPLETE
            if ready_count == len(TIMEFRAME_ORDER)
            else SnapshotStatus.PARTIAL
            if ready_count > 0
            else SnapshotStatus.UNAVAILABLE
        )
        if self.status != expected_status:
            raise ValueError(f"snapshot status must be {expected_status}")

        for frame in self.timeframes:
            if frame.confirmed_through is not None and frame.confirmed_through > self.as_of:
                raise ValueError("confirmed candle cannot close after snapshot as_of")
            developing = frame.developing_candle
            if developing is not None:
                if developing.start_at > self.as_of:
                    raise ValueError("developing candle cannot start after snapshot as_of")
                if developing.observed_at > self.as_of:
                    raise ValueError("developing candle cannot be observed after snapshot as_of")
        return self


class CanonicalMarketSnapshot(SnapshotCore):
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_snapshot_id(self) -> CanonicalMarketSnapshot:
        core = SnapshotCore.model_validate(self.model_dump(exclude={"snapshot_id"}))
        if self.snapshot_id != snapshot_fingerprint(core):
            raise ValueError("snapshot_id does not match canonical snapshot content")
        return self


def snapshot_fingerprint(core: SnapshotCore) -> str:
    """Return a deterministic ID for exactly the data available to analysis."""

    payload = core.model_dump(mode="json")
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(encoded.encode("utf-8")).hexdigest()
