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
from app.domains.research_v2.fair_value_gaps import (
    FairValueGap,
    FairValueGapReport,
    FvgDirection,
    FvgQualification,
    analyze_fair_value_gaps,
)
from app.domains.research_v2.indicators import rounded, true_ranges, wilder_average
from app.domains.research_v2.liquidity import (
    LiquidityReport,
    PoolLifecycle,
    SweepDirection,
    SweepEvent,
    analyze_liquidity,
)
from app.domains.research_v2.market_structure import (
    MarketStructureReport,
    StructureBreakEvent,
    StructureBreakKind,
    StructureDirection,
    SwingLayer,
    TimeframeMarketStructure,
    analyze_market_structure,
)
from app.domains.research_v2.versions import ORDER_BLOCK_ENGINE_VERSION


class OrderBlockDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"


class OrderBlockValidation(StrEnum):
    STRUCTURE_CONFIRMED = "STRUCTURE_CONFIRMED"
    DISPLACEMENT_CONFIRMED = "DISPLACEMENT_CONFIRMED"
    FVG_BACKED = "FVG_BACKED"
    LIQUIDITY_BACKED = "LIQUIDITY_BACKED"
    FVG_AND_LIQUIDITY_BACKED = "FVG_AND_LIQUIDITY_BACKED"


class OriginMoveType(StrEnum):
    GENUINE_CONTINUATION = "GENUINE_CONTINUATION"
    INTERNAL_RETRACEMENT = "INTERNAL_RETRACEMENT"
    STALLED_BREAK = "STALLED_BREAK"
    FALSE_BREAK = "FALSE_BREAK"


class OrderBlockLifecycle(StrEnum):
    FRESH = "FRESH"
    TOUCHED = "TOUCHED"
    MIDPOINT_REACHED = "MIDPOINT_REACHED"
    VALID_REACTION = "VALID_REACTION"
    STRONG_REACTION = "STRONG_REACTION"
    WEAK_REACTION = "WEAK_REACTION"
    INVALIDATED = "INVALIDATED"
    ROLE_FLIPPED = "ROLE_FLIPPED"
    STRICT_BREAKER = "STRICT_BREAKER"


class LiveOrderBlockState(StrEnum):
    NONE = "NONE"
    TOUCH_PENDING = "TOUCH_PENDING"
    MIDPOINT_PENDING = "MIDPOINT_PENDING"
    INVALIDATION_CLOSE_PENDING = "INVALIDATION_CLOSE_PENDING"


class OrderBlockConfig(ContractModel):
    atr_period: int = Field(default=14, ge=2)
    maximum_impulse_bars: int = Field(default=5, ge=1, le=20)
    maximum_origin_cluster_bars: int = Field(default=3, ge=1, le=10)
    minimum_net_displacement_atr: Decimal = Field(default=Decimal("1.00"), ge=0)
    minimum_impulse_efficiency: Decimal = Field(default=Decimal("0.60"), ge=0, le=1)
    directional_close_threshold: Decimal = Field(default=Decimal("0.75"), ge=0.5, le=1)
    false_break_window_bars: int = Field(default=3, ge=1, le=10)
    reaction_window_bars: int = Field(default=5, ge=1, le=20)
    valid_reaction_atr: Decimal = Field(default=Decimal("0.75"), ge=0)
    strong_reaction_atr: Decimal = Field(default=Decimal("1.50"), ge=0)
    invalidation_buffer_atr: Decimal = Field(default=Decimal("0.15"), ge=0)
    maximum_blocks_per_timeframe: int = Field(default=100, ge=10, le=500)

    @model_validator(mode="after")
    def validate_thresholds(self) -> "OrderBlockConfig":
        if self.strong_reaction_atr <= self.valid_reaction_atr:
            raise ValueError("strong reaction threshold must exceed valid threshold")
        return self


DEFAULT_ORDER_BLOCK_CONFIG = OrderBlockConfig()


class OrderBlockReaction(ContractModel):
    touch_candle_id: str = Field(min_length=1, max_length=512)
    touched_at: datetime
    touch_index: int = Field(ge=0)
    fill_ratio: Decimal = Field(ge=0, le=1)
    favorable_excursion_atr: Decimal = Field(ge=0)
    outcome_at: datetime | None = None


class LiveOrderBlockProbe(ContractModel):
    block_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    state: LiveOrderBlockState
    observed_at: datetime
    price: Decimal = Field(gt=0)
    fill_ratio: Decimal = Field(ge=0, le=1)
    decision_eligible: Literal[False] = False
    message: str = "Developing candle cannot confirm an Order Block reaction or invalidation."


class OrderBlock(ContractModel):
    block_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    layer: SwingLayer
    direction: OrderBlockDirection
    break_kind: StructureBreakKind
    validation: OrderBlockValidation
    origin_move_type: OriginMoveType
    lifecycle: OrderBlockLifecycle
    origin_candle_id: str = Field(min_length=1, max_length=512)
    origin_index: int = Field(ge=0)
    origin_cluster_candle_ids: tuple[str, ...]
    occurred_at: datetime
    confirmed_at: datetime
    break_candle_id: str = Field(min_length=1, max_length=512)
    break_index: int = Field(ge=0)
    broken_swing_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    broken_level: Decimal = Field(gt=0)
    required_break_close: Decimal = Field(gt=0)
    actual_break_close: Decimal = Field(gt=0)
    full_lower: Decimal = Field(gt=0)
    full_upper: Decimal = Field(gt=0)
    body_lower: Decimal = Field(gt=0)
    body_upper: Decimal = Field(gt=0)
    midpoint: Decimal = Field(gt=0)
    proximal: Decimal = Field(gt=0)
    distal: Decimal = Field(gt=0)
    invalidation_close: Decimal = Field(gt=0)
    net_displacement_atr: Decimal = Field(ge=0)
    impulse_efficiency: Decimal = Field(ge=0, le=1)
    break_close_location: Decimal = Field(ge=0, le=1)
    displacement_confirmed: bool
    linked_fvg_ids: tuple[str, ...] = ()
    linked_liquidity_event_ids: tuple[str, ...] = ()
    reaction: OrderBlockReaction | None = None
    invalidated_at: datetime | None = None
    role_flip_event_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    live_probe: LiveOrderBlockProbe | None = None
    decision_eligible: Literal[False] = False

    @model_validator(mode="after")
    def validate_zone(self) -> "OrderBlock":
        if self.full_upper <= self.full_lower or self.body_upper < self.body_lower:
            raise ValueError("Order Block boundaries must be ordered")
        if not self.full_lower < self.midpoint < self.full_upper:
            raise ValueError("Order Block midpoint must be inside the full range")
        return self


class TimeframeOrderBlocks(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    confirmed_through: datetime | None = None
    blocks: tuple[OrderBlock, ...] = ()
    reason: str | None = None


class OrderBlockReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = ORDER_BLOCK_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    structure_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    fvg_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    liquidity_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeOrderBlocks, ...]
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> "OrderBlockReport":
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("Order Block report must contain canonical timeframe order")
        return self


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode()).hexdigest()


def _is_opposite(candle: CanonicalCandle, direction: OrderBlockDirection) -> bool:
    return (
        candle.close < candle.open
        if direction == OrderBlockDirection.BULLISH
        else candle.close > candle.open
    )


def _origin_index(
    candles: tuple[CanonicalCandle, ...],
    break_index: int,
    direction: OrderBlockDirection,
    config: OrderBlockConfig,
) -> int | None:
    start = max(0, break_index - config.maximum_impulse_bars)
    return next(
        (index for index in range(break_index - 1, start - 1, -1) if _is_opposite(candles[index], direction)),
        None,
    )


def _origin_cluster(
    candles: tuple[CanonicalCandle, ...],
    origin_index: int,
    direction: OrderBlockDirection,
    config: OrderBlockConfig,
) -> tuple[CanonicalCandle, ...]:
    indexes = [origin_index]
    index = origin_index - 1
    while index >= 0 and len(indexes) < config.maximum_origin_cluster_bars:
        if not _is_opposite(candles[index], direction):
            break
        indexes.append(index)
        index -= 1
    return tuple(candles[index] for index in reversed(indexes))


def _efficiency(candles: tuple[CanonicalCandle, ...], start: int, end: int) -> float:
    closes = [float(candle.close) for candle in candles[start : end + 1]]
    if len(closes) < 2:
        return 0.0
    path = sum(abs(current - previous) for previous, current in zip(closes, closes[1:]))
    return abs(closes[-1] - closes[0]) / path if path else 0.0


def _close_location(candle: CanonicalCandle) -> float:
    span = float(candle.high - candle.low)
    return (float(candle.close - candle.low) / span) if span else 0.5


def _linked_fvgs(
    direction: OrderBlockDirection,
    origin_index: int,
    break_index: int,
    gaps: list[FairValueGap],
) -> list[FairValueGap]:
    expected = FvgDirection.BULLISH if direction == OrderBlockDirection.BULLISH else FvgDirection.BEARISH
    return [
        gap
        for gap in gaps
        if gap.direction == expected
        and gap.qualification == FvgQualification.DISPLACEMENT_QUALIFIED
        and gap.first_index >= origin_index
        and gap.third_index <= break_index
    ]


def _linked_sweeps(
    direction: OrderBlockDirection,
    occurred_at: datetime,
    confirmed_at: datetime,
    events: list[SweepEvent],
) -> list[SweepEvent]:
    expected = SweepDirection.BULLISH if direction == OrderBlockDirection.BULLISH else SweepDirection.BEARISH
    return [
        event
        for event in events
        if event.direction == expected
        and event.lifecycle in {PoolLifecycle.RECLAIMED, PoolLifecycle.FOLLOW_THROUGH}
        and occurred_at <= event.swept_at <= confirmed_at
    ]


def _origin_move_type(
    direction: OrderBlockDirection,
    layer: SwingLayer,
    event: StructureBreakEvent,
    candles: tuple[CanonicalCandle, ...],
    break_index: int,
    atr: float,
    displacement: bool,
    config: OrderBlockConfig,
) -> OriginMoveType:
    outcome = candles[break_index + 1 : break_index + 1 + config.false_break_window_bars]
    returned = any(
        float(candle.close) < float(event.broken_level)
        if direction == OrderBlockDirection.BULLISH
        else float(candle.close) > float(event.broken_level)
        for candle in outcome
    )
    if returned:
        return OriginMoveType.FALSE_BREAK
    follow_window = candles[break_index + 1 : break_index + 1 + config.reaction_window_bars]
    favorable = (
        max([float(candle.high) for candle in follow_window] + [float(event.actual_close)])
        - float(event.actual_close)
        if direction == OrderBlockDirection.BULLISH
        else float(event.actual_close)
        - min([float(candle.low) for candle in follow_window] + [float(event.actual_close)])
    )
    if not displacement or favorable / atr < float(config.valid_reaction_atr):
        return OriginMoveType.STALLED_BREAK
    if layer == SwingLayer.INTERNAL:
        return OriginMoveType.INTERNAL_RETRACEMENT
    return OriginMoveType.GENUINE_CONTINUATION


def _reaction_and_state(
    direction: OrderBlockDirection,
    lower: float,
    upper: float,
    invalidation: float,
    break_index: int,
    frame: TimeframeSnapshot,
    atrs: list[float | None],
    config: OrderBlockConfig,
) -> tuple[OrderBlockLifecycle, OrderBlockReaction | None, datetime | None]:
    candles = frame.confirmed_candles
    touch_index = None
    fill = 0.0
    invalidated_at = None
    width = upper - lower
    for index in range(break_index + 1, len(candles)):
        candle = candles[index]
        invalidated = (
            float(candle.close) < invalidation
            if direction == OrderBlockDirection.BULLISH
            else float(candle.close) > invalidation
        )
        if invalidated:
            invalidated_at = candle.end_at
            break
        touched = (
            float(candle.low) <= upper and float(candle.high) >= lower
            if direction == OrderBlockDirection.BULLISH
            else float(candle.high) >= lower and float(candle.low) <= upper
        )
        if touched and touch_index is None:
            touch_index = index
            penetration = upper - float(candle.low) if direction == OrderBlockDirection.BULLISH else float(candle.high) - lower
            fill = min(1.0, max(0.0, penetration / width))

    if invalidated_at is not None:
        return OrderBlockLifecycle.INVALIDATED, None, invalidated_at
    if touch_index is None:
        return OrderBlockLifecycle.FRESH, None, None

    atr = atrs[touch_index] or atrs[break_index] or width
    touch = candles[touch_index]
    if len(candles) < touch_index + 1 + config.reaction_window_bars:
        # The touch candle's extremes may precede its closing entry reference.
        # A partial observation window cannot release a completed reaction grade.
        return (
            OrderBlockLifecycle.MIDPOINT_REACHED if fill >= 0.5 else OrderBlockLifecycle.TOUCHED,
            OrderBlockReaction(touch_candle_id=touch.candle_id, touched_at=touch.end_at,
                touch_index=touch_index, fill_ratio=rounded(fill),
                favorable_excursion_atr=Decimal("0"), outcome_at=None),
            None,
        )
    outcome_end = min(len(candles), touch_index + 1 + config.reaction_window_bars)
    if direction == OrderBlockDirection.BULLISH:
        favorable = max([float(candle.high) for candle in candles[touch_index + 1:outcome_end]] + [float(touch.close)]) - float(touch.close)
    else:
        favorable = float(touch.close) - min([float(candle.low) for candle in candles[touch_index + 1:outcome_end]] + [float(touch.close)])
    favorable_atr = max(0.0, favorable / atr) if atr else 0.0
    outcome_at = candles[outcome_end - 1].end_at if outcome_end > touch_index else None
    reaction = OrderBlockReaction(
        touch_candle_id=touch.candle_id,
        touched_at=touch.end_at,
        touch_index=touch_index,
        fill_ratio=rounded(fill),
        favorable_excursion_atr=rounded(favorable_atr),
        outcome_at=outcome_at,
    )
    if favorable_atr >= float(config.strong_reaction_atr):
        lifecycle = OrderBlockLifecycle.STRONG_REACTION
    elif favorable_atr >= float(config.valid_reaction_atr):
        lifecycle = OrderBlockLifecycle.VALID_REACTION
    elif fill >= 0.5:
        lifecycle = OrderBlockLifecycle.MIDPOINT_REACHED
    elif favorable_atr > 0:
        lifecycle = OrderBlockLifecycle.WEAK_REACTION
    else:
        lifecycle = OrderBlockLifecycle.TOUCHED
    return lifecycle, reaction, None


def _live_probe(
    block_id: str,
    direction: OrderBlockDirection,
    lower: float,
    upper: float,
    invalidation: float,
    frame: TimeframeSnapshot,
) -> LiveOrderBlockProbe | None:
    candle = frame.developing_candle
    if candle is None:
        return None
    if direction == OrderBlockDirection.BULLISH:
        crossed = float(candle.close) < invalidation
        touched = float(candle.low) <= upper and float(candle.high) >= lower
        penetration = upper - float(candle.low)
    else:
        crossed = float(candle.close) > invalidation
        touched = float(candle.high) >= lower and float(candle.low) <= upper
        penetration = float(candle.high) - lower
    fill = min(1.0, max(0.0, penetration / (upper - lower))) if touched else 0.0
    state = (
        LiveOrderBlockState.INVALIDATION_CLOSE_PENDING
        if crossed
        else LiveOrderBlockState.MIDPOINT_PENDING
        if touched and fill >= 0.5
        else LiveOrderBlockState.TOUCH_PENDING
        if touched
        else LiveOrderBlockState.NONE
    )
    return LiveOrderBlockProbe(
        block_id=block_id,
        timeframe=frame.timeframe,
        state=state,
        observed_at=candle.observed_at,
        price=candle.close,
        fill_ratio=rounded(fill),
    )


def _event_index(candles: tuple[CanonicalCandle, ...], event: StructureBreakEvent) -> int | None:
    return next((index for index, candle in enumerate(candles) if candle.candle_id == event.event_candle_id), None)


def _build_block(
    frame: TimeframeSnapshot,
    event: StructureBreakEvent,
    all_structure_events: list[StructureBreakEvent],
    gaps: list[FairValueGap],
    liquidity_events: list[SweepEvent],
    atrs: list[float | None],
    config: OrderBlockConfig,
) -> OrderBlock | None:
    candles = frame.confirmed_candles
    break_index = _event_index(candles, event)
    if break_index is None:
        return None
    direction = (
        OrderBlockDirection.BULLISH
        if event.direction == StructureDirection.BULLISH
        else OrderBlockDirection.BEARISH
    )
    origin_index = _origin_index(candles, break_index, direction, config)
    atr = atrs[break_index]
    if origin_index is None or atr is None or atr <= 0:
        return None
    origin = candles[origin_index]
    cluster = _origin_cluster(candles, origin_index, direction, config)
    lower, upper = float(origin.low), float(origin.high)
    body_lower, body_upper = sorted((float(origin.open), float(origin.close)))
    midpoint = (lower + upper) / 2
    proximal = body_upper if direction == OrderBlockDirection.BULLISH else body_lower
    distal = lower if direction == OrderBlockDirection.BULLISH else upper
    invalidation = (
        distal - atr * float(config.invalidation_buffer_atr)
        if direction == OrderBlockDirection.BULLISH
        else distal + atr * float(config.invalidation_buffer_atr)
    )
    net = (
        max(0.0, float(event.actual_close) - proximal) / atr
        if direction == OrderBlockDirection.BULLISH
        else max(0.0, proximal - float(event.actual_close)) / atr
    )
    efficiency = _efficiency(candles, origin_index, break_index)
    close_location = _close_location(candles[break_index])
    directional_close = (
        close_location >= float(config.directional_close_threshold)
        if direction == OrderBlockDirection.BULLISH
        else close_location <= 1 - float(config.directional_close_threshold)
    )
    displacement = (
        net >= float(config.minimum_net_displacement_atr)
        and efficiency >= float(config.minimum_impulse_efficiency)
        and directional_close
    )
    linked_gaps = _linked_fvgs(direction, origin_index, break_index, gaps)
    linked_sweeps = _linked_sweeps(direction, origin.start_at, event.confirmed_at, liquidity_events)
    if linked_gaps and linked_sweeps:
        validation = OrderBlockValidation.FVG_AND_LIQUIDITY_BACKED
    elif linked_gaps:
        validation = OrderBlockValidation.FVG_BACKED
    elif linked_sweeps:
        validation = OrderBlockValidation.LIQUIDITY_BACKED
    elif displacement:
        validation = OrderBlockValidation.DISPLACEMENT_CONFIRMED
    else:
        validation = OrderBlockValidation.STRUCTURE_CONFIRMED
    move_type = _origin_move_type(
        direction, event.layer, event, candles, break_index, atr, displacement, config
    )
    block_id = _stable_id(
        ORDER_BLOCK_ENGINE_VERSION,
        frame.timeframe,
        event.layer,
        direction,
        origin.candle_id,
        event.event_id,
    )
    lifecycle, reaction, invalidated_at = _reaction_and_state(
        direction, lower, upper, invalidation, break_index, frame, atrs, config
    )
    role_event = None
    if invalidated_at is not None:
        opposite = (
            StructureDirection.BEARISH
            if direction == OrderBlockDirection.BULLISH
            else StructureDirection.BULLISH
        )
        role_event = next(
            (
                item
                for item in sorted(all_structure_events, key=lambda candidate: candidate.confirmed_at)
                if item.confirmed_at > invalidated_at and item.direction == opposite
            ),
            None,
        )
        if role_event is not None:
            strict_direction = (
                SweepDirection.BEARISH
                if direction == OrderBlockDirection.BULLISH
                else SweepDirection.BULLISH
            )
            strict = any(
                sweep.direction == strict_direction
                and sweep.lifecycle in {PoolLifecycle.RECLAIMED, PoolLifecycle.FOLLOW_THROUGH}
                and invalidated_at <= sweep.swept_at <= role_event.confirmed_at
                for sweep in liquidity_events
            )
            lifecycle = OrderBlockLifecycle.STRICT_BREAKER if strict else OrderBlockLifecycle.ROLE_FLIPPED
    live = (
        None
        if lifecycle in {
            OrderBlockLifecycle.INVALIDATED,
            OrderBlockLifecycle.ROLE_FLIPPED,
            OrderBlockLifecycle.STRICT_BREAKER,
        }
        else _live_probe(block_id, direction, lower, upper, invalidation, frame)
    )
    return OrderBlock(
        block_id=block_id,
        timeframe=frame.timeframe,
        layer=event.layer,
        direction=direction,
        break_kind=event.kind,
        validation=validation,
        origin_move_type=move_type,
        lifecycle=lifecycle,
        origin_candle_id=origin.candle_id,
        origin_index=origin_index,
        origin_cluster_candle_ids=tuple(candle.candle_id for candle in cluster),
        occurred_at=origin.start_at,
        confirmed_at=event.confirmed_at,
        break_candle_id=event.event_candle_id,
        break_index=break_index,
        broken_swing_id=event.broken_swing_id,
        broken_level=event.broken_level,
        required_break_close=event.required_close,
        actual_break_close=event.actual_close,
        full_lower=rounded(lower),
        full_upper=rounded(upper),
        body_lower=rounded(body_lower),
        body_upper=rounded(body_upper),
        midpoint=rounded(midpoint),
        proximal=rounded(proximal),
        distal=rounded(distal),
        invalidation_close=rounded(invalidation),
        net_displacement_atr=rounded(net),
        impulse_efficiency=rounded(efficiency),
        break_close_location=rounded(close_location),
        displacement_confirmed=displacement,
        linked_fvg_ids=tuple(gap.gap_id for gap in linked_gaps),
        linked_liquidity_event_ids=tuple(sweep.event_id for sweep in linked_sweeps),
        reaction=reaction,
        invalidated_at=invalidated_at,
        role_flip_event_id=role_event.event_id if role_event else None,
        live_probe=live,
    )


def _structure_events(structure: TimeframeMarketStructure) -> list[StructureBreakEvent]:
    events: list[StructureBreakEvent] = []
    if structure.internal is not None:
        events.extend(structure.internal.events)
    if structure.external is not None:
        events.extend(structure.external.events)
    return sorted(events, key=lambda event: (event.confirmed_at, event.layer, event.event_id))


def _timeframe_order_blocks(
    frame: TimeframeSnapshot,
    structure: TimeframeMarketStructure,
    gaps: list[FairValueGap],
    liquidity_events: list[SweepEvent],
    config: OrderBlockConfig,
) -> TimeframeOrderBlocks:
    if frame.status != DataStatus.READY or structure.status != DataStatus.READY:
        status = frame.status if frame.status != DataStatus.READY else structure.status
        return TimeframeOrderBlocks(
            timeframe=frame.timeframe,
            status=status,
            confirmed_through=frame.confirmed_through,
            reason=frame.reason or structure.reason or "structure unavailable",
        )
    atrs = wilder_average(true_ranges(frame.confirmed_candles), config.atr_period)
    events = _structure_events(structure)
    blocks = [
        block
        for event in events
        if (block := _build_block(frame, event, events, gaps, liquidity_events, atrs, config))
        is not None
    ]
    blocks = sorted(blocks, key=lambda block: (block.confirmed_at, block.block_id))[
        -config.maximum_blocks_per_timeframe :
    ]
    return TimeframeOrderBlocks(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        confirmed_through=frame.confirmed_through,
        blocks=tuple(blocks),
    )


def analyze_order_blocks(
    snapshot: CanonicalMarketSnapshot,
    config: OrderBlockConfig = DEFAULT_ORDER_BLOCK_CONFIG,
    structure: MarketStructureReport | None = None,
    fvgs: FairValueGapReport | None = None,
    liquidity: LiquidityReport | None = None,
) -> OrderBlockReport:
    structure = structure or analyze_market_structure(snapshot)
    fvgs = fvgs or analyze_fair_value_gaps(snapshot)
    liquidity = liquidity or analyze_liquidity(snapshot, structure=structure)
    if any(
        report.snapshot_id != snapshot.snapshot_id
        for report in (structure, fvgs, liquidity)
    ):
        raise ValueError("structure, FVG, and liquidity reports must belong to the supplied snapshot")
    if liquidity.structure_report_id != structure.report_id:
        raise ValueError("liquidity evidence must use the supplied structure report")
    structures = {item.timeframe: item for item in structure.timeframes}
    gaps_by_timeframe = {item.timeframe: list(item.gaps) for item in fvgs.timeframes}
    sweeps_by_timeframe = {
        item.timeframe: [pool.event for pool in item.pools if pool.event is not None]
        for item in liquidity.timeframes
    }
    results = tuple(
        _timeframe_order_blocks(
            frame,
            structures[frame.timeframe],
            gaps_by_timeframe[frame.timeframe],
            sweeps_by_timeframe[frame.timeframe],
            config,
        )
        for frame in snapshot.timeframes
    )
    ready = sum(item.status == DataStatus.READY for item in results)
    status = (
        SnapshotStatus.COMPLETE
        if ready == len(TIMEFRAME_ORDER)
        else SnapshotStatus.PARTIAL
        if ready
        else SnapshotStatus.UNAVAILABLE
    )
    flags = () if status == SnapshotStatus.COMPLETE else (f"timeframe_coverage:{ready}/{len(TIMEFRAME_ORDER)}",)
    return OrderBlockReport(
        report_id=_stable_id(
            ORDER_BLOCK_ENGINE_VERSION,
            snapshot.snapshot_id,
            structure.report_id,
            fvgs.report_id,
            liquidity.report_id,
        ),
        snapshot_id=snapshot.snapshot_id,
        structure_report_id=structure.report_id,
        fvg_report_id=fvgs.report_id,
        liquidity_report_id=liquidity.report_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        timeframes=results,
        quality_flags=flags,
    )
