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
from app.domains.research_v2.indicators import rounded, wilder_rsi
from app.domains.research_v2.versions import RSI_MOMENTUM_ENGINE_VERSION


class RsiRegime(StrEnum):
    BULLISH_CONTROL = "BULLISH_CONTROL"
    TRANSITION = "TRANSITION"
    BEARISH_CONTROL = "BEARISH_CONTROL"


class RsiDirection(StrEnum):
    RISING = "RISING"
    FALLING = "FALLING"
    FLAT = "FLAT"


class RsiBoundaryEvent(StrEnum):
    RECLAIMED_40 = "RECLAIMED_40"
    LOST_40 = "LOST_40"
    RECLAIMED_60 = "RECLAIMED_60"
    LOST_60 = "LOST_60"


class PriceMomentumState(StrEnum):
    POSITIVE_EXPANDING = "POSITIVE_EXPANDING"
    POSITIVE_FADING = "POSITIVE_FADING"
    NEGATIVE_EXPANDING = "NEGATIVE_EXPANDING"
    NEGATIVE_RECOVERING = "NEGATIVE_RECOVERING"
    FLAT = "FLAT"
    STEADY = "STEADY"


class RsiWaveCharacter(StrEnum):
    FLAT_WAVE = "FLAT_WAVE"
    SMOOTH_WAVE = "SMOOTH_WAVE"
    HARD_WAVE = "HARD_WAVE"
    SPIKE = "SPIKE"
    CHOPPY_WAVE = "CHOPPY_WAVE"
    MIXED_WAVE = "MIXED_WAVE"


class WaveDirection(StrEnum):
    UP = "UP"
    DOWN = "DOWN"
    FLAT = "FLAT"


class RsiMomentumConfig(ContractModel):
    rsi_period: int = Field(default=14, ge=2)
    minimum_history: int = Field(default=25, ge=10)
    direction_lookback: int = Field(default=3, ge=1)
    direction_threshold: Decimal = Field(default=Decimal("1.0"), gt=0)
    momentum_lookback: int = Field(default=10, ge=2)
    momentum_change_lookback: int = Field(default=3, ge=1)
    momentum_change_threshold_pct: Decimal = Field(default=Decimal("0.25"), gt=0)
    momentum_flat_pct: Decimal = Field(default=Decimal("0.10"), ge=0)
    wave_lookback: int = Field(default=10, ge=5)
    wave_direction_threshold: Decimal = Field(default=Decimal("2.0"), gt=0)
    meaningful_step: Decimal = Field(default=Decimal("0.5"), gt=0)
    spike_step: Decimal = Field(default=Decimal("8.0"), gt=0)
    spike_share: Decimal = Field(default=Decimal("0.45"), gt=0, le=1)
    smooth_efficiency: Decimal = Field(default=Decimal("0.65"), gt=0, le=1)
    choppy_efficiency: Decimal = Field(default=Decimal("0.25"), ge=0, lt=1)
    hard_average_step: Decimal = Field(default=Decimal("2.5"), gt=0)
    hard_maximum_step: Decimal = Field(default=Decimal("5.0"), gt=0)

    @model_validator(mode="after")
    def validate_config(self) -> RsiMomentumConfig:
        required = max(
            self.rsi_period + self.wave_lookback,
            self.momentum_lookback + self.momentum_change_lookback + 1,
            self.rsi_period + self.direction_lookback + 1,
        )
        if self.minimum_history < required:
            raise ValueError(f"minimum_history must be at least {required}")
        if self.choppy_efficiency >= self.smooth_efficiency:
            raise ValueError("choppy efficiency must be below smooth efficiency")
        return self


DEFAULT_RSI_MOMENTUM_CONFIG = RsiMomentumConfig()


class RsiWaveAssessment(ContractModel):
    character: RsiWaveCharacter
    direction: WaveDirection
    path_points: int = Field(ge=2)
    net_change: Decimal
    total_variation: Decimal = Field(ge=0)
    efficiency_ratio: Decimal = Field(ge=0, le=1)
    average_absolute_step: Decimal = Field(ge=0)
    maximum_step: Decimal = Field(ge=0)
    spike_share: Decimal = Field(ge=0, le=1)
    reversal_count: int = Field(ge=0)
    summary: str = Field(min_length=1, max_length=512)


class DevelopingRsiPulse(ContractModel):
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    preview_rsi14: Decimal
    change_from_confirmed_rsi: Decimal
    preview_regime: RsiRegime
    decision_eligible: Literal[False] = False
    message: str = "Open-candle RSI is a preview only and cannot change the confirmed verdict."


class TimeframeRsiMomentumAssessment(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    candles_used: int = Field(ge=0)
    required_candles: int = Field(ge=1)
    confirmed_through: datetime | None = None
    rsi14: Decimal | None = Field(default=None, ge=0, le=100)
    previous_rsi14: Decimal | None = Field(default=None, ge=0, le=100)
    regime: RsiRegime | None = None
    direction: RsiDirection | None = None
    boundary_events: tuple[RsiBoundaryEvent, ...] = ()
    momentum_state: PriceMomentumState | None = None
    roc_10_pct: Decimal | None = None
    roc_change_3_pct_points: Decimal | None = None
    wave: RsiWaveAssessment | None = None
    developing_pulse: DevelopingRsiPulse | None = None
    reason: str | None = None
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_assessment(self) -> TimeframeRsiMomentumAssessment:
        computed = (
            self.rsi14,
            self.previous_rsi14,
            self.regime,
            self.direction,
            self.momentum_state,
            self.roc_10_pct,
            self.roc_change_3_pct_points,
            self.wave,
        )
        if self.status == DataStatus.READY:
            if any(item is None for item in computed) or self.confirmed_through is None:
                raise ValueError("READY RSI assessment requires all confirmed metrics")
            if self.reason is not None:
                raise ValueError("READY RSI assessment cannot carry an unavailable reason")
        else:
            if any(item is not None for item in computed) or self.boundary_events:
                raise ValueError("non-READY RSI assessment cannot expose confirmed metrics")
            if self.reason is None:
                raise ValueError("non-READY RSI assessment requires a reason")
        return self


class RsiMomentumReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = RSI_MOMENTUM_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeRsiMomentumAssessment, ...]
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> RsiMomentumReport:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("RSI report must contain M, W, D, 1H, and 15m in canonical order")
        ready_count = sum(item.status == DataStatus.READY for item in self.timeframes)
        expected = (
            SnapshotStatus.COMPLETE
            if ready_count == len(TIMEFRAME_ORDER)
            else SnapshotStatus.PARTIAL
            if ready_count
            else SnapshotStatus.UNAVAILABLE
        )
        if self.status != expected:
            raise ValueError(f"RSI report status must be {expected}")
        return self


def _regime(value: float) -> RsiRegime:
    if value > 60.0:
        return RsiRegime.BULLISH_CONTROL
    if value < 40.0:
        return RsiRegime.BEARISH_CONTROL
    return RsiRegime.TRANSITION


def _boundary_events(previous: float, current: float) -> tuple[RsiBoundaryEvent, ...]:
    events: list[RsiBoundaryEvent] = []
    if previous <= 40.0 < current:
        events.append(RsiBoundaryEvent.RECLAIMED_40)
    if previous >= 40.0 > current:
        events.append(RsiBoundaryEvent.LOST_40)
    if previous <= 60.0 < current:
        events.append(RsiBoundaryEvent.RECLAIMED_60)
    if previous >= 60.0 > current:
        events.append(RsiBoundaryEvent.LOST_60)
    return tuple(events)


def classify_rsi_wave(
    values: list[float],
    config: RsiMomentumConfig = DEFAULT_RSI_MOMENTUM_CONFIG,
) -> RsiWaveAssessment:
    if len(values) != config.wave_lookback:
        raise ValueError(f"RSI wave requires exactly {config.wave_lookback} path points")
    steps = [current - previous for previous, current in zip(values, values[1:])]
    absolute_steps = [abs(step) for step in steps]
    total_variation = sum(absolute_steps)
    net_change = values[-1] - values[0]
    efficiency = 0.0 if total_variation == 0 else abs(net_change) / total_variation
    maximum_step = max(absolute_steps, default=0.0)
    spike_share = 0.0 if total_variation == 0 else maximum_step / total_variation
    meaningful_signs = [
        1 if step > 0 else -1
        for step in steps
        if abs(step) >= float(config.meaningful_step)
    ]
    reversals = sum(
        current != previous for previous, current in zip(meaningful_signs, meaningful_signs[1:])
    )
    average_step = 0.0 if not absolute_steps else total_variation / len(absolute_steps)

    if total_variation < 2.0 and abs(net_change) < 1.0:
        character = RsiWaveCharacter.FLAT_WAVE
        summary = "RSI is nearly unchanged across the confirmed wave window."
    elif (
        maximum_step >= float(config.spike_step)
        and spike_share >= float(config.spike_share)
    ):
        character = RsiWaveCharacter.SPIKE
        summary = "One confirmed RSI step dominates the recent path."
    elif efficiency >= float(config.smooth_efficiency) and reversals <= 2:
        character = RsiWaveCharacter.SMOOTH_WAVE
        summary = "RSI is moving directionally with limited confirmed zig-zag."
    elif efficiency <= float(config.choppy_efficiency) or reversals >= 5:
        character = RsiWaveCharacter.CHOPPY_WAVE
        summary = "RSI path is inefficient or repeatedly reversing."
    elif (
        average_step >= float(config.hard_average_step)
        or maximum_step >= float(config.hard_maximum_step)
    ):
        character = RsiWaveCharacter.HARD_WAVE
        summary = "RSI steps are forceful, but not concentrated enough to be a spike."
    else:
        character = RsiWaveCharacter.MIXED_WAVE
        summary = "RSI path is neither clearly smooth, forceful, spiking, nor choppy."

    direction = (
        WaveDirection.UP
        if net_change >= float(config.wave_direction_threshold)
        else WaveDirection.DOWN
        if net_change <= -float(config.wave_direction_threshold)
        else WaveDirection.FLAT
    )
    return RsiWaveAssessment(
        character=character,
        direction=direction,
        path_points=len(values),
        net_change=rounded(net_change),
        total_variation=rounded(total_variation),
        efficiency_ratio=rounded(efficiency, "0.000001"),
        average_absolute_step=rounded(average_step),
        maximum_step=rounded(maximum_step),
        spike_share=rounded(spike_share, "0.000001"),
        reversal_count=reversals,
        summary=summary,
    )


def _roc(closes: list[float], end_index: int, lookback: int) -> float:
    previous = closes[end_index - lookback]
    if previous == 0:
        return 0.0
    return ((closes[end_index] - previous) / previous) * 100.0


def _momentum_state(
    current: float,
    change: float,
    config: RsiMomentumConfig,
) -> PriceMomentumState:
    if abs(current) < float(config.momentum_flat_pct):
        return PriceMomentumState.FLAT
    threshold = float(config.momentum_change_threshold_pct)
    if current > 0 and change >= threshold:
        return PriceMomentumState.POSITIVE_EXPANDING
    if current > 0 and change <= -threshold:
        return PriceMomentumState.POSITIVE_FADING
    if current < 0 and change <= -threshold:
        return PriceMomentumState.NEGATIVE_EXPANDING
    if current < 0 and change >= threshold:
        return PriceMomentumState.NEGATIVE_RECOVERING
    return PriceMomentumState.STEADY


def _unavailable(
    frame: TimeframeSnapshot,
    config: RsiMomentumConfig,
    reason: str,
    *,
    status: DataStatus = DataStatus.INSUFFICIENT_DATA,
) -> TimeframeRsiMomentumAssessment:
    return TimeframeRsiMomentumAssessment(
        timeframe=frame.timeframe,
        status=status,
        candles_used=len(frame.confirmed_candles),
        required_candles=config.minimum_history,
        confirmed_through=frame.confirmed_through,
        reason=reason,
    )


def analyze_timeframe_rsi_momentum(
    frame: TimeframeSnapshot,
    config: RsiMomentumConfig = DEFAULT_RSI_MOMENTUM_CONFIG,
) -> TimeframeRsiMomentumAssessment:
    if frame.status != DataStatus.READY:
        return _unavailable(
            frame,
            config,
            frame.reason or f"source timeframe status is {frame.status}",
            status=frame.status,
        )
    if len(frame.confirmed_candles) < config.minimum_history:
        return _unavailable(
            frame,
            config,
            f"requires at least {config.minimum_history} confirmed candles; received "
            f"{len(frame.confirmed_candles)}",
        )

    closes = [float(candle.close) for candle in frame.confirmed_candles]
    rsi_series = wilder_rsi(closes, config.rsi_period)
    rsi_values = [value for value in rsi_series if value is not None]
    if len(rsi_values) < config.wave_lookback:
        return _unavailable(frame, config, "RSI wave warm-up is incomplete")
    current_rsi = rsi_values[-1]
    previous_rsi = rsi_values[-2]
    direction_change = rsi_values[-1] - rsi_values[-1 - config.direction_lookback]
    direction = (
        RsiDirection.RISING
        if direction_change >= float(config.direction_threshold)
        else RsiDirection.FALLING
        if direction_change <= -float(config.direction_threshold)
        else RsiDirection.FLAT
    )
    current_roc = _roc(closes, len(closes) - 1, config.momentum_lookback)
    previous_roc = _roc(
        closes,
        len(closes) - 1 - config.momentum_change_lookback,
        config.momentum_lookback,
    )
    roc_change = current_roc - previous_roc

    developing_pulse = None
    if frame.developing_candle is not None:
        preview_series = wilder_rsi(
            [*closes, float(frame.developing_candle.close)], config.rsi_period
        )
        preview_rsi = preview_series[-1]
        if preview_rsi is not None:
            developing_pulse = DevelopingRsiPulse(
                observed_at=frame.developing_candle.observed_at,
                completion_ratio=frame.developing_candle.completion_ratio,
                preview_rsi14=rounded(preview_rsi),
                change_from_confirmed_rsi=rounded(preview_rsi - current_rsi),
                preview_regime=_regime(preview_rsi),
            )

    return TimeframeRsiMomentumAssessment(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        candles_used=len(frame.confirmed_candles),
        required_candles=config.minimum_history,
        confirmed_through=frame.confirmed_through,
        rsi14=rounded(current_rsi),
        previous_rsi14=rounded(previous_rsi),
        regime=_regime(current_rsi),
        direction=direction,
        boundary_events=_boundary_events(previous_rsi, current_rsi),
        momentum_state=_momentum_state(current_roc, roc_change, config),
        roc_10_pct=rounded(current_roc),
        roc_change_3_pct_points=rounded(roc_change),
        wave=classify_rsi_wave(rsi_values[-config.wave_lookback :], config),
        developing_pulse=developing_pulse,
    )


def analyze_rsi_momentum(
    snapshot: CanonicalMarketSnapshot,
    config: RsiMomentumConfig = DEFAULT_RSI_MOMENTUM_CONFIG,
) -> RsiMomentumReport:
    assessments = tuple(
        analyze_timeframe_rsi_momentum(frame, config) for frame in snapshot.timeframes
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
        f"{RSI_MOMENTUM_ENGINE_VERSION}:{snapshot.snapshot_id}".encode("utf-8")
    ).hexdigest()
    quality_flags = (
        ()
        if status == SnapshotStatus.COMPLETE
        else (f"timeframe_coverage:{ready_count}/{len(TIMEFRAME_ORDER)}",)
    )
    return RsiMomentumReport(
        report_id=report_id,
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        timeframes=assessments,
        quality_flags=quality_flags,
    )
