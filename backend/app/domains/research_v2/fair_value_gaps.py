from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import (
    CanonicalCandle,
    CanonicalMarketSnapshot,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    SnapshotStatus,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.indicators import rounded, true_ranges, wilder_average
from app.domains.research_v2.versions import FAIR_VALUE_GAP_ENGINE_VERSION


class FvgDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"


class FvgQualification(StrEnum):
    RAW = "RAW"
    DISPLACEMENT_QUALIFIED = "DISPLACEMENT_QUALIFIED"


class FvgLifecycle(StrEnum):
    OPEN = "OPEN"
    TOUCHED = "TOUCHED"
    PARTIAL = "PARTIAL"
    MIDPOINT_REACHED = "MIDPOINT_REACHED"
    FILLED = "FILLED"
    INVERSION_PENDING = "INVERSION_PENDING"
    INVERTED = "INVERTED"


class LiveFvgState(StrEnum):
    NONE = "NONE"
    TOUCH_PENDING = "TOUCH_PENDING"
    MIDPOINT_PENDING = "MIDPOINT_PENDING"
    FILL_PENDING = "FILL_PENDING"
    INVERSION_CLOSE_PENDING = "INVERSION_CLOSE_PENDING"


class FairValueGapConfig(ContractModel):
    atr_period: int = Field(default=14, ge=2)
    minimum_gap_atr: Decimal = Field(default=Decimal("0.10"), ge=0)
    minimum_displacement_range_atr: Decimal = Field(default=Decimal("1.00"), ge=0)
    minimum_displacement_body_ratio: Decimal = Field(default=Decimal("0.60"), ge=0, le=1)
    inversion_buffer_atr: Decimal = Field(default=Decimal("0.10"), ge=0)
    maximum_gaps_per_timeframe: int = Field(default=100, ge=10, le=500)


DEFAULT_FAIR_VALUE_GAP_CONFIG = FairValueGapConfig()


class LiveFvgProbe(ContractModel):
    gap_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    state: LiveFvgState
    observed_at: datetime
    price: Decimal = Field(gt=0)
    fill_ratio: Decimal = Field(ge=0, le=1)
    decision_eligible: Literal[False] = False
    message: str = "Developing candle cannot confirm FVG touch, fill, or inversion."


class FairValueGap(ContractModel):
    gap_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    direction: FvgDirection
    qualification: FvgQualification
    lifecycle: FvgLifecycle
    first_candle_id: str = Field(min_length=1, max_length=512)
    middle_candle_id: str = Field(min_length=1, max_length=512)
    third_candle_id: str = Field(min_length=1, max_length=512)
    first_index: int = Field(ge=0)
    middle_index: int = Field(ge=1)
    third_index: int = Field(ge=2)
    occurred_at: datetime
    confirmed_at: datetime
    lower: Decimal = Field(gt=0)
    upper: Decimal = Field(gt=0)
    midpoint: Decimal = Field(gt=0)
    width_atr: Decimal = Field(ge=0)
    middle_range_atr: Decimal = Field(ge=0)
    middle_body_ratio: Decimal = Field(ge=0, le=1)
    fill_ratio: Decimal = Field(ge=0, le=1)
    first_touch_candle_id: str | None = Field(default=None, min_length=1, max_length=512)
    first_touched_at: datetime | None = None
    midpoint_reached_at: datetime | None = None
    filled_at: datetime | None = None
    inversion_close_at: datetime | None = None
    inverted_at: datetime | None = None
    live_probe: LiveFvgProbe | None = None
    decision_eligible: Literal[False] = False

    @model_validator(mode="after")
    def validate_zone(self) -> "FairValueGap":
        if self.upper <= self.lower or not self.lower < self.midpoint < self.upper:
            raise ValueError("FVG boundaries and midpoint must form a positive zone")
        if (self.first_touch_candle_id is None) != (self.first_touched_at is None):
            raise ValueError("FVG first-touch identity and date must be supplied together")
        return self


class TimeframeFairValueGaps(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    confirmed_through: datetime | None = None
    gaps: tuple[FairValueGap, ...] = ()
    reason: str | None = None


class FairValueGapReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = FAIR_VALUE_GAP_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeFairValueGaps, ...]
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> "FairValueGapReport":
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("FVG report must contain canonical timeframe order")
        return self


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode()).hexdigest()


def _history_state(
    direction: FvgDirection,
    lower: float,
    upper: float,
    candles: tuple[CanonicalCandle, ...],
    start_index: int,
    atrs: list[float | None],
    config: FairValueGapConfig,
) -> tuple[FvgLifecycle, float, int | None, int | None, int | None, int | None, int | None]:
    width = upper - lower
    best_fill = 0.0
    first_touch = midpoint_at = filled_at = inversion_close = inverted_at = None
    lifecycle = FvgLifecycle.OPEN
    for index in range(start_index, len(candles)):
        candle = candles[index]
        atr = atrs[index]
        if direction == FvgDirection.BULLISH:
            touched = float(candle.low) <= upper
            penetration = upper - float(candle.low)
            crossed = atr is not None and float(candle.close) < lower - atr * float(config.inversion_buffer_atr)
        else:
            touched = float(candle.high) >= lower
            penetration = float(candle.high) - lower
            crossed = atr is not None and float(candle.close) > upper + atr * float(config.inversion_buffer_atr)

        if touched:
            if first_touch is None:
                first_touch = index
            best_fill = max(best_fill, min(1.0, max(0.0, penetration / width)))
            lifecycle = FvgLifecycle.TOUCHED if best_fill == 0 else FvgLifecycle.PARTIAL
            if best_fill >= 0.5 and midpoint_at is None:
                midpoint_at = index
                lifecycle = FvgLifecycle.MIDPOINT_REACHED
            if best_fill >= 1 and filled_at is None:
                filled_at = index
                lifecycle = FvgLifecycle.FILLED

        # A retest can close beyond the inversion buffer as well. Preserve the
        # first confirming close and evaluate later bars before starting it.
        if crossed and inversion_close is None:
            inversion_close = index
            lifecycle = FvgLifecycle.INVERSION_PENDING
            continue
        if inversion_close is not None and index > inversion_close:
            retested = (
                float(candle.high) >= lower and float(candle.close) < lower
                if direction == FvgDirection.BULLISH
                else float(candle.low) <= upper and float(candle.close) > upper
            )
            if retested:
                inverted_at = index
                lifecycle = FvgLifecycle.INVERTED
                break
    if inverted_at is not None:
        lifecycle = FvgLifecycle.INVERTED
    elif inversion_close is not None:
        lifecycle = FvgLifecycle.INVERSION_PENDING
    elif best_fill >= 1:
        lifecycle = FvgLifecycle.FILLED
    elif best_fill >= 0.5:
        lifecycle = FvgLifecycle.MIDPOINT_REACHED
    elif first_touch is not None and best_fill > 0:
        lifecycle = FvgLifecycle.PARTIAL
    elif first_touch is not None:
        lifecycle = FvgLifecycle.TOUCHED
    else:
        lifecycle = FvgLifecycle.OPEN
    return lifecycle, best_fill, first_touch, midpoint_at, filled_at, inversion_close, inverted_at


def _live_probe(
    gap_id: str,
    direction: FvgDirection,
    lower: float,
    upper: float,
    prior_fill: float,
    frame: TimeframeSnapshot,
    atr: float,
    config: FairValueGapConfig,
) -> LiveFvgProbe | None:
    candle = frame.developing_candle
    if candle is None or atr <= 0:
        return None
    width = upper - lower
    if direction == FvgDirection.BULLISH:
        penetration = upper - float(candle.low)
        crossed = float(candle.close) < lower - atr * float(config.inversion_buffer_atr)
    else:
        penetration = float(candle.high) - lower
        crossed = float(candle.close) > upper + atr * float(config.inversion_buffer_atr)
    if penetration < 0:
        return LiveFvgProbe(
            gap_id=gap_id,
            timeframe=frame.timeframe,
            state=LiveFvgState.NONE,
            observed_at=candle.observed_at,
            price=candle.close,
            fill_ratio=rounded(prior_fill),
        )
    fill = max(prior_fill, min(1.0, penetration / width))
    state = (
        LiveFvgState.INVERSION_CLOSE_PENDING
        if crossed
        else LiveFvgState.FILL_PENDING
        if fill >= 1
        else LiveFvgState.MIDPOINT_PENDING
        if fill >= 0.5
        else LiveFvgState.TOUCH_PENDING
    )
    return LiveFvgProbe(
        gap_id=gap_id,
        timeframe=frame.timeframe,
        state=state,
        observed_at=candle.observed_at,
        price=candle.close,
        fill_ratio=rounded(fill),
    )


def _build_gap(
    frame: TimeframeSnapshot,
    index: int,
    direction: FvgDirection,
    lower: float,
    upper: float,
    atrs: list[float | None],
    config: FairValueGapConfig,
) -> FairValueGap:
    candles = frame.confirmed_candles
    first, middle, third = candles[index - 2], candles[index - 1], candles[index]
    atr = atrs[index - 1] or atrs[index] or (upper - lower)
    middle_range = float(middle.high - middle.low)
    body_ratio = abs(float(middle.close - middle.open)) / middle_range if middle_range else 0
    range_atr = middle_range / atr if atr else 0
    qualification = (
        FvgQualification.DISPLACEMENT_QUALIFIED
        if range_atr >= float(config.minimum_displacement_range_atr)
        and body_ratio >= float(config.minimum_displacement_body_ratio)
        else FvgQualification.RAW
    )
    gap_id = _stable_id(
        FAIR_VALUE_GAP_ENGINE_VERSION,
        frame.timeframe,
        direction,
        first.candle_id,
        middle.candle_id,
        third.candle_id,
    )
    lifecycle, fill, touched, midpoint_at, filled_at, inversion_close, inverted_at = _history_state(
        direction, lower, upper, candles, index + 1, atrs, config
    )
    live = (
        None
        if lifecycle == FvgLifecycle.INVERTED
        else _live_probe(gap_id, direction, lower, upper, fill, frame, atrs[-1] or atr, config)
    )
    return FairValueGap(
        gap_id=gap_id,
        timeframe=frame.timeframe,
        direction=direction,
        qualification=qualification,
        lifecycle=lifecycle,
        first_candle_id=first.candle_id,
        middle_candle_id=middle.candle_id,
        third_candle_id=third.candle_id,
        first_index=index - 2,
        middle_index=index - 1,
        third_index=index,
        occurred_at=first.start_at,
        confirmed_at=third.end_at,
        lower=rounded(lower),
        upper=rounded(upper),
        midpoint=rounded((lower + upper) / 2),
        width_atr=rounded((upper - lower) / atr if atr else 0),
        middle_range_atr=rounded(range_atr),
        middle_body_ratio=rounded(body_ratio),
        fill_ratio=rounded(fill),
        first_touch_candle_id=candles[touched].candle_id if touched is not None else None,
        first_touched_at=candles[touched].end_at if touched is not None else None,
        midpoint_reached_at=candles[midpoint_at].end_at if midpoint_at is not None else None,
        filled_at=candles[filled_at].end_at if filled_at is not None else None,
        inversion_close_at=candles[inversion_close].end_at if inversion_close is not None else None,
        inverted_at=candles[inverted_at].end_at if inverted_at is not None else None,
        live_probe=live,
    )


def analyze_timeframe_fair_value_gaps(
    frame: TimeframeSnapshot,
    config: FairValueGapConfig = DEFAULT_FAIR_VALUE_GAP_CONFIG,
) -> TimeframeFairValueGaps:
    if frame.status != DataStatus.READY:
        return TimeframeFairValueGaps(
            timeframe=frame.timeframe,
            status=frame.status,
            confirmed_through=frame.confirmed_through,
            reason=frame.reason,
        )
    candles = frame.confirmed_candles
    if len(candles) < config.atr_period:
        return TimeframeFairValueGaps(
            timeframe=frame.timeframe,
            status=DataStatus.INSUFFICIENT_DATA,
            confirmed_through=frame.confirmed_through,
            reason=f"requires at least {config.atr_period} confirmed candles for ATR filtering",
        )
    atrs = wilder_average(true_ranges(candles), config.atr_period)
    gaps: list[FairValueGap] = []
    for index in range(2, len(candles)):
        atr = atrs[index - 1] or atrs[index]
        if atr is None or atr <= 0:
            continue
        first, third = candles[index - 2], candles[index]
        direction: FvgDirection | None = None
        lower = upper = 0.0
        if float(third.low) > float(first.high):
            direction, lower, upper = FvgDirection.BULLISH, float(first.high), float(third.low)
        elif float(third.high) < float(first.low):
            direction, lower, upper = FvgDirection.BEARISH, float(third.high), float(first.low)
        if direction is None or (upper - lower) / atr < float(config.minimum_gap_atr):
            continue
        gaps.append(_build_gap(frame, index, direction, lower, upper, atrs, config))
    gaps = sorted(gaps, key=lambda gap: (gap.confirmed_at, gap.gap_id))[-config.maximum_gaps_per_timeframe :]
    return TimeframeFairValueGaps(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        confirmed_through=frame.confirmed_through,
        gaps=tuple(gaps),
    )


def analyze_fair_value_gaps(
    snapshot: CanonicalMarketSnapshot,
    config: FairValueGapConfig = DEFAULT_FAIR_VALUE_GAP_CONFIG,
) -> FairValueGapReport:
    results = tuple(analyze_timeframe_fair_value_gaps(frame, config) for frame in snapshot.timeframes)
    ready = sum(item.status == DataStatus.READY for item in results)
    status = (
        SnapshotStatus.COMPLETE
        if ready == len(TIMEFRAME_ORDER)
        else SnapshotStatus.PARTIAL
        if ready
        else SnapshotStatus.UNAVAILABLE
    )
    flags = () if status == SnapshotStatus.COMPLETE else (f"timeframe_coverage:{ready}/{len(TIMEFRAME_ORDER)}",)
    return FairValueGapReport(
        report_id=_stable_id(FAIR_VALUE_GAP_ENGINE_VERSION, snapshot.snapshot_id),
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        timeframes=results,
        quality_flags=flags,
    )
