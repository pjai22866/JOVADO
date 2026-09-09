from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import (
    CanonicalMarketSnapshot,
    CompletionRatio,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    SnapshotStatus,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.indicators import (
    efficiency_ratio,
    rounded,
    true_ranges,
    wilder_average,
)
from app.domains.research_v2.versions import VELOCITY_ENGINE_VERSION


class VelocityDirection(StrEnum):
    UP = "UP"
    DOWN = "DOWN"
    FLAT = "FLAT"


class VelocityPace(StrEnum):
    STALLED = "STALLED"
    SLOW = "SLOW"
    MODERATE = "MODERATE"
    FAST = "FAST"
    EXTREME = "EXTREME"


class VelocityChange(StrEnum):
    ACCELERATING = "ACCELERATING"
    DECELERATING = "DECELERATING"
    STEADY = "STEADY"
    REVERSING = "REVERSING"


class PathQuality(StrEnum):
    EFFICIENT = "EFFICIENT"
    MIXED = "MIXED"
    CHOPPY = "CHOPPY"


class VelocityConfig(ContractModel):
    atr_period: int = Field(default=14, ge=2)
    base_lookback: int = Field(default=10, ge=3)
    recent_lookback: int = Field(default=3, ge=1)
    minimum_history: int = Field(default=30, ge=20)
    flat_velocity_atr_per_bar: Decimal = Field(default=Decimal("0.05"), ge=0)
    slow_velocity_atr_per_bar: Decimal = Field(default=Decimal("0.15"), gt=0)
    moderate_velocity_atr_per_bar: Decimal = Field(default=Decimal("0.35"), gt=0)
    fast_velocity_atr_per_bar: Decimal = Field(default=Decimal("0.70"), gt=0)
    acceleration_threshold_atr_per_bar: Decimal = Field(default=Decimal("0.05"), gt=0)
    efficient_path_at: Decimal = Field(default=Decimal("0.65"), ge=0, le=1)
    choppy_path_at: Decimal = Field(default=Decimal("0.25"), ge=0, le=1)

    @model_validator(mode="after")
    def validate_config(self) -> VelocityConfig:
        required = max(
            self.atr_period,
            self.base_lookback + 1,
            (self.recent_lookback * 2) + 1,
        )
        if self.minimum_history < required:
            raise ValueError(f"minimum_history must be at least {required}")
        pace_boundaries = (
            self.flat_velocity_atr_per_bar,
            self.slow_velocity_atr_per_bar,
            self.moderate_velocity_atr_per_bar,
            self.fast_velocity_atr_per_bar,
        )
        if (
            pace_boundaries != tuple(sorted(pace_boundaries))
            or len(set(pace_boundaries)) != 4
        ):
            raise ValueError("velocity pace boundaries must be strictly increasing")
        if self.choppy_path_at >= self.efficient_path_at:
            raise ValueError("choppy path threshold must be below efficient path threshold")
        return self


DEFAULT_VELOCITY_CONFIG = VelocityConfig()


class DevelopingVelocityPulse(ContractModel):
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    displacement_from_confirmed_atr: Decimal
    direction: VelocityDirection
    decision_eligible: Literal[False] = False
    message: str = "Open-candle displacement is context only; it is not confirmed velocity."


class TimeframeVelocityAssessment(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    candles_used: int = Field(ge=0)
    required_candles: int = Field(ge=1)
    confirmed_through: datetime | None = None
    direction: VelocityDirection | None = None
    pace: VelocityPace | None = None
    change: VelocityChange | None = None
    path_quality: PathQuality | None = None
    atr14: Decimal | None = Field(default=None, ge=0)
    roc_10_pct: Decimal | None = None
    velocity_atr_per_bar: Decimal | None = None
    recent_velocity_atr_per_bar: Decimal | None = None
    prior_velocity_atr_per_bar: Decimal | None = None
    acceleration_atr_per_bar: Decimal | None = None
    path_efficiency: Decimal | None = Field(default=None, ge=0, le=1)
    developing_pulse: DevelopingVelocityPulse | None = None
    reason: str | None = None
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_assessment(self) -> TimeframeVelocityAssessment:
        computed = (
            self.direction,
            self.pace,
            self.change,
            self.path_quality,
            self.atr14,
            self.roc_10_pct,
            self.velocity_atr_per_bar,
            self.recent_velocity_atr_per_bar,
            self.prior_velocity_atr_per_bar,
            self.acceleration_atr_per_bar,
            self.path_efficiency,
        )
        if self.status == DataStatus.READY:
            if any(item is None for item in computed) or self.confirmed_through is None:
                raise ValueError("READY velocity assessment requires all confirmed metrics")
            if self.reason is not None:
                raise ValueError("READY velocity assessment cannot carry an unavailable reason")
        else:
            if any(item is not None for item in computed):
                raise ValueError("non-READY velocity assessment cannot expose confirmed metrics")
            if self.reason is None:
                raise ValueError("non-READY velocity assessment requires a reason")
        return self


class VelocityReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = VELOCITY_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeVelocityAssessment, ...]
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> VelocityReport:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("velocity report must contain M, W, D, 1H, and 15m in canonical order")
        ready_count = sum(item.status == DataStatus.READY for item in self.timeframes)
        expected = (
            SnapshotStatus.COMPLETE
            if ready_count == len(TIMEFRAME_ORDER)
            else SnapshotStatus.PARTIAL
            if ready_count
            else SnapshotStatus.UNAVAILABLE
        )
        if self.status != expected:
            raise ValueError(f"velocity report status must be {expected}")
        return self


def _direction(value: float, config: VelocityConfig) -> VelocityDirection:
    threshold = float(config.flat_velocity_atr_per_bar)
    if value >= threshold:
        return VelocityDirection.UP
    if value <= -threshold:
        return VelocityDirection.DOWN
    return VelocityDirection.FLAT


def _pace(value: float, config: VelocityConfig) -> VelocityPace:
    absolute = abs(value)
    if absolute < float(config.flat_velocity_atr_per_bar):
        return VelocityPace.STALLED
    if absolute < float(config.slow_velocity_atr_per_bar):
        return VelocityPace.SLOW
    if absolute < float(config.moderate_velocity_atr_per_bar):
        return VelocityPace.MODERATE
    if absolute < float(config.fast_velocity_atr_per_bar):
        return VelocityPace.FAST
    return VelocityPace.EXTREME


def _velocity_change(
    recent: float,
    prior: float,
    config: VelocityConfig,
) -> VelocityChange:
    flat = float(config.flat_velocity_atr_per_bar)
    threshold = float(config.acceleration_threshold_atr_per_bar)
    if (recent >= flat and prior <= -flat) or (recent <= -flat and prior >= flat):
        return VelocityChange.REVERSING
    if abs(recent) >= abs(prior) + threshold:
        return VelocityChange.ACCELERATING
    if abs(recent) <= max(0.0, abs(prior) - threshold):
        return VelocityChange.DECELERATING
    return VelocityChange.STEADY


def _path_quality(value: float, config: VelocityConfig) -> PathQuality:
    if value >= float(config.efficient_path_at):
        return PathQuality.EFFICIENT
    if value <= float(config.choppy_path_at):
        return PathQuality.CHOPPY
    return PathQuality.MIXED


def _unavailable(
    frame: TimeframeSnapshot,
    config: VelocityConfig,
    reason: str,
    *,
    status: DataStatus = DataStatus.INSUFFICIENT_DATA,
) -> TimeframeVelocityAssessment:
    return TimeframeVelocityAssessment(
        timeframe=frame.timeframe,
        status=status,
        candles_used=len(frame.confirmed_candles),
        required_candles=config.minimum_history,
        confirmed_through=frame.confirmed_through,
        reason=reason,
    )


def analyze_timeframe_velocity(
    frame: TimeframeSnapshot,
    config: VelocityConfig = DEFAULT_VELOCITY_CONFIG,
) -> TimeframeVelocityAssessment:
    if frame.status != DataStatus.READY:
        return _unavailable(
            frame,
            config,
            frame.reason or f"source timeframe status is {frame.status}",
            status=frame.status,
        )
    candles = frame.confirmed_candles
    if len(candles) < config.minimum_history:
        return _unavailable(
            frame,
            config,
            f"requires at least {config.minimum_history} confirmed candles; "
            f"received {len(candles)}",
        )

    closes = [float(candle.close) for candle in candles]
    atr_series = wilder_average(true_ranges(candles), config.atr_period)
    atr = atr_series[-1]
    if atr is None:
        return _unavailable(frame, config, "ATR warm-up is incomplete")
    if atr == 0:
        base_velocity = recent_velocity = prior_velocity = acceleration = 0.0
    else:
        base_velocity = (
            closes[-1] - closes[-1 - config.base_lookback]
        ) / (atr * config.base_lookback)
        recent_velocity = (
            closes[-1] - closes[-1 - config.recent_lookback]
        ) / (atr * config.recent_lookback)
        prior_velocity = (
            closes[-1 - config.recent_lookback]
            - closes[-1 - (config.recent_lookback * 2)]
        ) / (atr * config.recent_lookback)
        acceleration = recent_velocity - prior_velocity
    prior_close = closes[-1 - config.base_lookback]
    roc = 0.0 if prior_close == 0 else ((closes[-1] - prior_close) / prior_close) * 100.0
    path = closes[-1 - config.base_lookback :]
    path_efficiency = efficiency_ratio(path)

    developing_pulse = None
    if frame.developing_candle is not None:
        displacement = (
            0.0
            if atr == 0
            else (float(frame.developing_candle.close) - closes[-1]) / atr
        )
        developing_pulse = DevelopingVelocityPulse(
            observed_at=frame.developing_candle.observed_at,
            completion_ratio=frame.developing_candle.completion_ratio,
            displacement_from_confirmed_atr=rounded(displacement),
            direction=_direction(displacement, config),
        )

    return TimeframeVelocityAssessment(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        candles_used=len(candles),
        required_candles=config.minimum_history,
        confirmed_through=frame.confirmed_through,
        direction=_direction(base_velocity, config),
        pace=_pace(base_velocity, config),
        change=_velocity_change(recent_velocity, prior_velocity, config),
        path_quality=_path_quality(path_efficiency, config),
        atr14=rounded(atr),
        roc_10_pct=rounded(roc),
        velocity_atr_per_bar=rounded(base_velocity),
        recent_velocity_atr_per_bar=rounded(recent_velocity),
        prior_velocity_atr_per_bar=rounded(prior_velocity),
        acceleration_atr_per_bar=rounded(acceleration),
        path_efficiency=rounded(path_efficiency, "0.000001"),
        developing_pulse=developing_pulse,
    )


def analyze_velocity(
    snapshot: CanonicalMarketSnapshot,
    config: VelocityConfig = DEFAULT_VELOCITY_CONFIG,
) -> VelocityReport:
    assessments = tuple(
        analyze_timeframe_velocity(frame, config) for frame in snapshot.timeframes
    )
    ready_count = sum(item.status == DataStatus.READY for item in assessments)
    status = (
        SnapshotStatus.COMPLETE
        if ready_count == len(TIMEFRAME_ORDER)
        else SnapshotStatus.PARTIAL
        if ready_count
        else SnapshotStatus.UNAVAILABLE
    )
    report_id = sha256(
        f"{VELOCITY_ENGINE_VERSION}:{snapshot.snapshot_id}".encode("utf-8")
    ).hexdigest()
    quality_flags = (
        ()
        if status == SnapshotStatus.COMPLETE
        else (f"timeframe_coverage:{ready_count}/{len(TIMEFRAME_ORDER)}",)
    )
    return VelocityReport(
        report_id=report_id,
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        timeframes=assessments,
        quality_flags=quality_flags,
    )
