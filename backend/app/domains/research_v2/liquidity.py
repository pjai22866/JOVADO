from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from statistics import median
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
from app.domains.research_v2.market_structure import (
    MarketStructureReport,
    SwingKind,
    SwingLayer,
    SwingPoint,
    TimeframeMarketStructure,
    analyze_market_structure,
)
from app.domains.research_v2.support_resistance import (
    LevelRole,
    LevelSourceKind,
    LevelZone,
    SupportResistanceReport,
    analyze_support_resistance,
)
from app.domains.research_v2.versions import LIQUIDITY_ENGINE_VERSION


class LiquiditySide(StrEnum):
    BUY_SIDE = "BUY_SIDE"
    SELL_SIDE = "SELL_SIDE"


class PoolKind(StrEnum):
    EXTERNAL_SWING_HIGH = "EXTERNAL_SWING_HIGH"
    EXTERNAL_SWING_LOW = "EXTERNAL_SWING_LOW"
    INTERNAL_SWING_HIGH = "INTERNAL_SWING_HIGH"
    INTERNAL_SWING_LOW = "INTERNAL_SWING_LOW"
    EQUAL_HIGHS = "EQUAL_HIGHS"
    EQUAL_LOWS = "EQUAL_LOWS"
    PRIOR_PERIOD_HIGH = "PRIOR_PERIOD_HIGH"
    PRIOR_PERIOD_LOW = "PRIOR_PERIOD_LOW"


class PoolLifecycle(StrEnum):
    FRESH = "FRESH"
    ARMED = "ARMED"
    SWEPT_PENDING_RECLAIM = "SWEPT_PENDING_RECLAIM"
    RECLAIMED = "RECLAIMED"
    FOLLOW_THROUGH = "FOLLOW_THROUGH"
    FAILED_RECLAIM = "FAILED_RECLAIM"
    ACCEPTED_BREAK = "ACCEPTED_BREAK"
    EXPIRED_NO_RECLAIM = "EXPIRED_NO_RECLAIM"


class SweepDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"


class PenetrationClass(StrEnum):
    SHALLOW = "SHALLOW"
    CONTROLLED = "CONTROLLED"
    DEEP = "DEEP"


class ReclaimKind(StrEnum):
    SAME_CANDLE = "SAME_CANDLE"
    MULTI_CANDLE = "MULTI_CANDLE"
    NONE = "NONE"


class LiveSweepState(StrEnum):
    NONE = "NONE"
    APPROACHING = "APPROACHING"
    PENETRATING = "PENETRATING"
    RECLAIM_CLOSE_PENDING = "RECLAIM_CLOSE_PENDING"


class LiquidityConfig(ContractModel):
    atr_period: int = Field(default=14, ge=2)
    equal_pool_tolerance_atr: Decimal = Field(default=Decimal("0.10"), ge=0)
    minimum_penetration_atr: Decimal = Field(default=Decimal("0.05"), ge=0)
    controlled_penetration_atr: Decimal = Field(default=Decimal("0.35"), gt=0)
    deep_penetration_atr: Decimal = Field(default=Decimal("0.75"), gt=0)
    reclaim_buffer_atr: Decimal = Field(default=Decimal("0.02"), ge=0)
    reclaim_window_bars: int = Field(default=3, ge=0, le=10)
    accepted_break_atr: Decimal = Field(default=Decimal("0.15"), ge=0)
    follow_through_atr: Decimal = Field(default=Decimal("0.75"), gt=0)
    follow_through_window_bars: int = Field(default=5, ge=1, le=20)
    failure_buffer_atr: Decimal = Field(default=Decimal("0.05"), ge=0)
    arm_distance_atr: Decimal = Field(default=Decimal("0.50"), gt=0)
    context_distance_pct: Decimal = Field(default=Decimal("0.0035"), ge=0)
    maximum_pools_per_timeframe: int = Field(default=100, ge=10, le=300)

    @model_validator(mode="after")
    def validate_thresholds(self) -> LiquidityConfig:
        if self.deep_penetration_atr <= self.controlled_penetration_atr:
            raise ValueError("deep penetration threshold must exceed controlled threshold")
        return self


DEFAULT_LIQUIDITY_CONFIG = LiquidityConfig()


class LiquiditySource(ContractModel):
    source_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    swing_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    swing_layer: SwingLayer | None = None
    swing_kind: SwingKind
    price: Decimal = Field(gt=0)
    origin_candle_id: str = Field(min_length=1, max_length=512)
    confirmation_candle_id: str = Field(min_length=1, max_length=512)
    occurred_at: datetime
    confirmed_at: datetime
    confirmed_index: int = Field(ge=0)
    atr14: Decimal = Field(gt=0)


class SweepEvent(ContractModel):
    event_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    pool_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    direction: SweepDirection
    lifecycle: PoolLifecycle
    sweep_candle_id: str = Field(min_length=1, max_length=512)
    swept_at: datetime
    sweep_index: int = Field(ge=0)
    swept_boundary: Decimal = Field(gt=0)
    sweep_extreme: Decimal = Field(gt=0)
    penetration_atr: Decimal = Field(ge=0)
    penetration_class: PenetrationClass
    reclaim_kind: ReclaimKind
    reclaim_candle_id: str | None = Field(default=None, min_length=1, max_length=512)
    reclaimed_at: datetime | None = None
    reclaim_index: int | None = Field(default=None, ge=0)
    reclaim_close: Decimal | None = Field(default=None, gt=0)
    required_reclaim_close: Decimal = Field(gt=0)
    reclaim_delay_bars: int | None = Field(default=None, ge=0)
    close_location_ratio: Decimal | None = Field(default=None, ge=0, le=1)
    body_atr: Decimal | None = Field(default=None, ge=0)
    wick_atr: Decimal = Field(ge=0)
    volume_ratio: Decimal | None = Field(default=None, ge=0)
    follow_through_atr: Decimal | None = Field(default=None, ge=0)
    follow_through_at: datetime | None = None
    invalidation_close: Decimal | None = Field(default=None, gt=0)
    invalidated_at: datetime | None = None
    accepted_break_at: datetime | None = None
    context_zone_ids: tuple[str, ...] = ()
    context_timeframes: tuple[MarketTimeframe, ...] = ()
    decision_eligible: Literal[False] = False

    @model_validator(mode="after")
    def validate_reclaim(self) -> SweepEvent:
        reclaimed = self.reclaim_kind != ReclaimKind.NONE
        fields = (self.reclaim_candle_id, self.reclaimed_at, self.reclaim_index, self.reclaim_close)
        if reclaimed != all(value is not None for value in fields):
            raise ValueError("reclaim fields must be supplied together")
        return self


class LiveSweepProbe(ContractModel):
    pool_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    state: LiveSweepState
    observed_at: datetime
    price: Decimal = Field(gt=0)
    penetration_atr: Decimal = Field(ge=0)
    decision_eligible: Literal[False] = False
    message: str = "Developing candle cannot confirm a sweep or reclaim."


class LiquidityPool(ContractModel):
    pool_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    side: LiquiditySide
    kind: PoolKind
    lower: Decimal = Field(gt=0)
    upper: Decimal = Field(gt=0)
    reference_price: Decimal = Field(gt=0)
    sources: tuple[LiquiditySource, ...]
    confirmed_at: datetime
    lifecycle: PoolLifecycle
    event: SweepEvent | None = None
    context_zone_ids: tuple[str, ...] = ()
    context_timeframes: tuple[MarketTimeframe, ...] = ()
    live_probe: LiveSweepProbe | None = None
    decision_eligible: Literal[False] = False


class TimeframeLiquidity(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    confirmed_through: datetime | None = None
    pools: tuple[LiquidityPool, ...] = ()
    latest_bullish_sweep: SweepEvent | None = None
    latest_bearish_sweep: SweepEvent | None = None
    reason: str | None = None


class LiquidityReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = LIQUIDITY_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    structure_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    level_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeLiquidity, ...]
    latest_bullish_sweep: SweepEvent | None = None
    latest_bearish_sweep: SweepEvent | None = None
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> LiquidityReport:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("liquidity report must contain canonical timeframe order")
        return self


@dataclass(frozen=True)
class _Candidate:
    source: LiquiditySource


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode()).hexdigest()


def _atr_series(frame: TimeframeSnapshot, period: int) -> list[float | None]:
    return wilder_average(true_ranges(frame.confirmed_candles), period)


def _source_from_swing(point: SwingPoint) -> LiquiditySource | None:
    if point.atr14 is None or point.atr14 <= 0:
        return None
    return LiquiditySource(
        source_id=_stable_id(LIQUIDITY_ENGINE_VERSION, point.swing_id),
        timeframe=point.timeframe,
        swing_id=point.swing_id,
        swing_layer=point.layer,
        swing_kind=point.kind,
        price=point.price,
        origin_candle_id=point.origin_candle_id,
        confirmation_candle_id=point.confirmation_candle_id,
        occurred_at=point.occurred_at,
        confirmed_at=point.confirmed_at,
        confirmed_index=point.confirmed_index,
        atr14=point.atr14,
    )


def _sources(structure: TimeframeMarketStructure, levels: list[LevelZone]) -> list[LiquiditySource]:
    if structure.internal is None or structure.external is None:
        return []
    external_origins = {(point.origin_candle_id, point.kind) for point in structure.external.swings}
    result = [source for point in structure.external.swings if (source := _source_from_swing(point))]
    result.extend(
        source
        for point in structure.internal.swings
        if (point.origin_candle_id, point.kind) not in external_origins
        and (source := _source_from_swing(point))
    )
    known = {source.source_id for source in result}
    for zone in levels:
        for item in zone.sources:
            if item.kind not in {LevelSourceKind.PRIOR_PERIOD_HIGH, LevelSourceKind.PRIOR_PERIOD_LOW}:
                continue
            source_id = _stable_id(LIQUIDITY_ENGINE_VERSION, item.source_id)
            if source_id in known:
                continue
            result.append(
                LiquiditySource(
                    source_id=source_id,
                    timeframe=item.timeframe,
                    swing_kind=item.swing_kind,
                    price=item.price,
                    origin_candle_id=item.origin_candle_id,
                    confirmation_candle_id=item.confirmation_candle_id,
                    occurred_at=item.occurred_at,
                    confirmed_at=item.confirmed_at,
                    confirmed_index=item.confirmed_index,
                    atr14=item.atr14,
                )
            )
            known.add(source_id)
    return result


def _cluster_sources(sources: list[LiquiditySource], config: LiquidityConfig) -> list[list[LiquiditySource]]:
    groups: list[list[LiquiditySource]] = []
    for kind in (SwingKind.HIGH, SwingKind.LOW):
        for source in sorted((item for item in sources if item.swing_kind == kind), key=lambda item: item.price):
            matching = next(
                (
                    group
                    for group in groups
                    if group[0].swing_kind == kind
                    and max([float(item.price) for item in group] + [float(source.price)])
                    - min([float(item.price) for item in group] + [float(source.price)])
                    <= median([float(item.atr14) for item in group] + [float(source.atr14)])
                    * float(config.equal_pool_tolerance_atr)
                ),
                None,
            )
            if matching is None:
                groups.append([source])
            else:
                matching.append(source)
    return groups


def _pool_kind(group: list[LiquiditySource]) -> PoolKind:
    high = group[0].swing_kind == SwingKind.HIGH
    if len(group) >= 2:
        return PoolKind.EQUAL_HIGHS if high else PoolKind.EQUAL_LOWS
    source = group[0]
    if source.swing_layer == SwingLayer.EXTERNAL:
        return PoolKind.EXTERNAL_SWING_HIGH if high else PoolKind.EXTERNAL_SWING_LOW
    if source.swing_layer == SwingLayer.INTERNAL:
        return PoolKind.INTERNAL_SWING_HIGH if high else PoolKind.INTERNAL_SWING_LOW
    return PoolKind.PRIOR_PERIOD_HIGH if high else PoolKind.PRIOR_PERIOD_LOW


def _volume_ratio(candles: tuple[CanonicalCandle, ...], index: int) -> Decimal | None:
    candle = candles[index]
    history = [item.volume for item in candles[max(0, index - 20):index] if item.volume is not None]
    if candle.volume is None or len(history) < 5 or sum(history) <= 0:
        return None
    return rounded(candle.volume / (sum(history) / len(history)))


def _context_zones(side: LiquiditySide, lower: float, upper: float, zones: list[LevelZone], config: LiquidityConfig) -> list[LevelZone]:
    role = LevelRole.RESISTANCE if side == LiquiditySide.BUY_SIDE else LevelRole.SUPPORT
    center = (lower + upper) / 2
    return [
        zone
        for zone in zones
        if zone.current_role == role
        and (
            max(float(zone.lower), lower) <= min(float(zone.upper), upper)
            or abs(float(zone.center) - center) <= center * float(config.context_distance_pct)
        )
    ]


def _penetration_class(value: float, config: LiquidityConfig) -> PenetrationClass:
    if value < float(config.controlled_penetration_atr):
        return PenetrationClass.SHALLOW
    if value <= float(config.deep_penetration_atr):
        return PenetrationClass.CONTROLLED
    return PenetrationClass.DEEP


def _close_location(candle: CanonicalCandle) -> Decimal:
    span = float(candle.high - candle.low)
    return rounded((float(candle.close - candle.low) / span) if span > 0 else 0.5)


def _detect_event(
    pool_id: str,
    side: LiquiditySide,
    lower: float,
    upper: float,
    confirmed_index: int,
    frame: TimeframeSnapshot,
    atrs: list[float | None],
    context: list[LevelZone],
    config: LiquidityConfig,
) -> SweepEvent | None:
    candles = frame.confirmed_candles
    for index in range(confirmed_index + 1, len(candles)):
        atr = atrs[index]
        if atr is None or atr <= 0:
            continue
        candle = candles[index]
        minimum = atr * float(config.minimum_penetration_atr)
        if side == LiquiditySide.SELL_SIDE:
            penetrated = float(candle.low) < lower - minimum
            extreme = float(candle.low)
            penetration = max(0.0, lower - extreme) / atr
            direction = SweepDirection.BULLISH
            required_reclaim = upper + atr * float(config.reclaim_buffer_atr)
        else:
            penetrated = float(candle.high) > upper + minimum
            extreme = float(candle.high)
            penetration = max(0.0, extreme - upper) / atr
            direction = SweepDirection.BEARISH
            required_reclaim = lower - atr * float(config.reclaim_buffer_atr)
        if not penetrated:
            continue

        reclaim_index = None
        search_end = min(len(candles) - 1, index + config.reclaim_window_bars)
        for candidate_index in range(index, search_end + 1):
            close = float(candles[candidate_index].close)
            if (side == LiquiditySide.SELL_SIDE and close >= required_reclaim) or (
                side == LiquiditySide.BUY_SIDE and close <= required_reclaim
            ):
                reclaim_index = candidate_index
                break

        event_context = [zone for zone in context if zone.confirmed_at <= candle.end_at]
        context_ids = tuple(sorted(zone.zone_id for zone in event_context))
        context_timeframes = tuple(
            timeframe
            for timeframe in TIMEFRAME_ORDER
            if any(zone.timeframe == timeframe for zone in event_context)
        )
        reclaim = candles[reclaim_index] if reclaim_index is not None else None
        lifecycle = PoolLifecycle.SWEPT_PENDING_RECLAIM
        accepted_at = invalidated_at = follow_at = None
        follow_value = None
        invalidation = None
        if reclaim is None:
            accepted_boundary = (
                lower - atr * float(config.accepted_break_atr)
                if side == LiquiditySide.SELL_SIDE
                else upper + atr * float(config.accepted_break_atr)
            )
            accepted = next(
                (
                    item
                    for item in candles[index : search_end + 1]
                    if (side == LiquiditySide.SELL_SIDE and float(item.close) < accepted_boundary)
                    or (side == LiquiditySide.BUY_SIDE and float(item.close) > accepted_boundary)
                ),
                None,
            )
            if accepted is not None:
                lifecycle, accepted_at = PoolLifecycle.ACCEPTED_BREAK, accepted.end_at
            elif search_end < len(candles) - 1:
                lifecycle = PoolLifecycle.EXPIRED_NO_RECLAIM
        else:
            lifecycle = PoolLifecycle.RECLAIMED
            invalidation = (
                extreme - atr * float(config.failure_buffer_atr)
                if direction == SweepDirection.BULLISH
                else extreme + atr * float(config.failure_buffer_atr)
            )
            outcome_end = min(len(candles) - 1, reclaim_index + config.follow_through_window_bars)
            follow_value = 0.0
            for outcome in candles[reclaim_index + 1 : outcome_end + 1]:
                if direction == SweepDirection.BULLISH:
                    if float(outcome.close) < invalidation:
                        lifecycle, invalidated_at = PoolLifecycle.FAILED_RECLAIM, outcome.end_at
                        break
                    move = (float(outcome.high) - float(reclaim.close)) / atr
                else:
                    if float(outcome.close) > invalidation:
                        lifecycle, invalidated_at = PoolLifecycle.FAILED_RECLAIM, outcome.end_at
                        break
                    move = (float(reclaim.close) - float(outcome.low)) / atr
                follow_value = max(follow_value, move)
                if follow_value >= float(config.follow_through_atr):
                    lifecycle, follow_at = PoolLifecycle.FOLLOW_THROUGH, outcome.end_at
                    break

        sweep_wick = (
            float(candle.close) - float(candle.low)
            if direction == SweepDirection.BULLISH
            else float(candle.high) - float(candle.close)
        )
        return SweepEvent(
            event_id=_stable_id(LIQUIDITY_ENGINE_VERSION, pool_id, candle.candle_id),
            pool_id=pool_id,
            timeframe=frame.timeframe,
            direction=direction,
            lifecycle=lifecycle,
            sweep_candle_id=candle.candle_id,
            swept_at=candle.end_at,
            sweep_index=index,
            swept_boundary=rounded(lower if side == LiquiditySide.SELL_SIDE else upper),
            sweep_extreme=rounded(extreme),
            penetration_atr=rounded(penetration),
            penetration_class=_penetration_class(penetration, config),
            reclaim_kind=(
                ReclaimKind.NONE
                if reclaim is None
                else ReclaimKind.SAME_CANDLE
                if reclaim_index == index
                else ReclaimKind.MULTI_CANDLE
            ),
            reclaim_candle_id=reclaim.candle_id if reclaim else None,
            reclaimed_at=reclaim.end_at if reclaim else None,
            reclaim_index=reclaim_index,
            reclaim_close=reclaim.close if reclaim else None,
            required_reclaim_close=rounded(required_reclaim),
            reclaim_delay_bars=reclaim_index - index if reclaim_index is not None else None,
            close_location_ratio=_close_location(reclaim) if reclaim else None,
            body_atr=rounded(abs(float(reclaim.close - reclaim.open)) / atr) if reclaim else None,
            wick_atr=rounded(max(sweep_wick, 0.0) / atr),
            volume_ratio=_volume_ratio(candles, index),
            follow_through_atr=rounded(max(follow_value, 0.0)) if follow_value is not None else None,
            follow_through_at=follow_at,
            invalidation_close=rounded(invalidation) if invalidation is not None else None,
            invalidated_at=invalidated_at,
            accepted_break_at=accepted_at,
            context_zone_ids=context_ids,
            context_timeframes=context_timeframes,
        )
    return None


def _live_probe(pool_id: str, side: LiquiditySide, lower: float, upper: float, frame: TimeframeSnapshot, atr: float, config: LiquidityConfig) -> LiveSweepProbe | None:
    candle = frame.developing_candle
    if candle is None or atr <= 0:
        return None
    minimum = atr * float(config.minimum_penetration_atr)
    distance = (
        max(0.0, float(candle.close) - upper) / atr
        if side == LiquiditySide.BUY_SIDE
        else max(0.0, lower - float(candle.close)) / atr
    )
    if side == LiquiditySide.SELL_SIDE:
        penetrated = float(candle.low) < lower - minimum
        reclaimed = penetrated and float(candle.close) >= upper + atr * float(config.reclaim_buffer_atr)
        approaching = 0 <= float(candle.close) - upper <= atr * float(config.arm_distance_atr)
        penetration = max(0.0, lower - float(candle.low)) / atr
    else:
        penetrated = float(candle.high) > upper + minimum
        reclaimed = penetrated and float(candle.close) <= lower - atr * float(config.reclaim_buffer_atr)
        approaching = 0 <= lower - float(candle.close) <= atr * float(config.arm_distance_atr)
        penetration = max(0.0, float(candle.high) - upper) / atr
    state = (
        LiveSweepState.RECLAIM_CLOSE_PENDING
        if reclaimed
        else LiveSweepState.PENETRATING
        if penetrated
        else LiveSweepState.APPROACHING
        if approaching
        else LiveSweepState.NONE
    )
    return LiveSweepProbe(
        pool_id=pool_id,
        timeframe=frame.timeframe,
        state=state,
        observed_at=candle.observed_at,
        price=candle.close,
        penetration_atr=rounded(penetration if penetrated else distance),
    )


def _build_pool(group: list[LiquiditySource], frame: TimeframeSnapshot, atrs: list[float | None], zones: list[LevelZone], config: LiquidityConfig) -> LiquidityPool:
    sources = sorted(group, key=lambda source: (source.confirmed_at, source.source_id))
    lower, upper = min(source.price for source in sources), max(source.price for source in sources)
    reference = rounded(median(float(source.price) for source in sources))
    side = LiquiditySide.BUY_SIDE if sources[0].swing_kind == SwingKind.HIGH else LiquiditySide.SELL_SIDE
    pool_id = _stable_id(LIQUIDITY_ENGINE_VERSION, frame.timeframe, side, *(source.source_id for source in sources))
    context = _context_zones(side, float(lower), float(upper), zones, config)
    event = _detect_event(
        pool_id,
        side,
        float(lower),
        float(upper),
        max(source.confirmed_index for source in sources),
        frame,
        atrs,
        context,
        config,
    )
    final_atr = atrs[-1] or median(float(source.atr14) for source in sources)
    probe = None if event else _live_probe(pool_id, side, float(lower), float(upper), frame, final_atr, config)
    if event:
        lifecycle = event.lifecycle
    else:
        close = float(frame.confirmed_candles[-1].close)
        distance = (float(lower) - close) / final_atr if side == LiquiditySide.BUY_SIDE else (close - float(upper)) / final_atr
        lifecycle = PoolLifecycle.ARMED if 0 <= distance <= float(config.arm_distance_atr) else PoolLifecycle.FRESH
    return LiquidityPool(
        pool_id=pool_id,
        timeframe=frame.timeframe,
        side=side,
        kind=_pool_kind(sources),
        lower=lower,
        upper=upper,
        reference_price=reference,
        sources=tuple(sources),
        confirmed_at=max(source.confirmed_at for source in sources),
        lifecycle=lifecycle,
        event=event,
        context_zone_ids=tuple(sorted(zone.zone_id for zone in context)),
        context_timeframes=tuple(tf for tf in TIMEFRAME_ORDER if any(zone.timeframe == tf for zone in context)),
        live_probe=probe,
    )


def _timeframe_liquidity(frame: TimeframeSnapshot, structure: TimeframeMarketStructure, level_zones: list[LevelZone], all_zones: list[LevelZone], config: LiquidityConfig) -> TimeframeLiquidity:
    if frame.status != DataStatus.READY or structure.status != DataStatus.READY:
        status = frame.status if frame.status != DataStatus.READY else structure.status
        return TimeframeLiquidity(timeframe=frame.timeframe, status=status, confirmed_through=frame.confirmed_through, reason=frame.reason or structure.reason or "structure unavailable")
    atrs = _atr_series(frame, config.atr_period)
    pools = [
        _build_pool(group, frame, atrs, all_zones, config)
        for group in _cluster_sources(_sources(structure, level_zones), config)
    ]
    pools = sorted(pools, key=lambda pool: (pool.reference_price, pool.pool_id))[-config.maximum_pools_per_timeframe:]
    events = [pool.event for pool in pools if pool.event is not None]
    bullish = [event for event in events if event.direction == SweepDirection.BULLISH]
    bearish = [event for event in events if event.direction == SweepDirection.BEARISH]
    return TimeframeLiquidity(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        confirmed_through=frame.confirmed_through,
        pools=tuple(pools),
        latest_bullish_sweep=max(bullish, key=lambda event: event.swept_at, default=None),
        latest_bearish_sweep=max(bearish, key=lambda event: event.swept_at, default=None),
    )


def analyze_liquidity(
    snapshot: CanonicalMarketSnapshot,
    config: LiquidityConfig = DEFAULT_LIQUIDITY_CONFIG,
    structure: MarketStructureReport | None = None,
    levels: SupportResistanceReport | None = None,
) -> LiquidityReport:
    structure = structure or analyze_market_structure(snapshot)
    levels = levels or analyze_support_resistance(snapshot, structure=structure)
    if structure.snapshot_id != snapshot.snapshot_id or levels.snapshot_id != snapshot.snapshot_id:
        raise ValueError("structure and level reports must belong to the supplied snapshot")
    structures = {item.timeframe: item for item in structure.timeframes}
    level_maps = {item.timeframe: item for item in levels.timeframes}
    all_zones = [zone for item in levels.timeframes for zone in item.zones]
    results = tuple(
        _timeframe_liquidity(frame, structures[frame.timeframe], list(level_maps[frame.timeframe].zones), all_zones, config)
        for frame in snapshot.timeframes
    )
    ready = sum(item.status == DataStatus.READY for item in results)
    status = SnapshotStatus.COMPLETE if ready == len(TIMEFRAME_ORDER) else SnapshotStatus.PARTIAL if ready else SnapshotStatus.UNAVAILABLE
    bullish = [item.latest_bullish_sweep for item in results if item.latest_bullish_sweep]
    bearish = [item.latest_bearish_sweep for item in results if item.latest_bearish_sweep]
    flags = () if status == SnapshotStatus.COMPLETE else (f"timeframe_coverage:{ready}/{len(TIMEFRAME_ORDER)}",)
    return LiquidityReport(
        report_id=_stable_id(LIQUIDITY_ENGINE_VERSION, snapshot.snapshot_id, structure.report_id, levels.report_id),
        snapshot_id=snapshot.snapshot_id,
        structure_report_id=structure.report_id,
        level_report_id=levels.report_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        timeframes=results,
        latest_bullish_sweep=max(bullish, key=lambda event: event.swept_at, default=None),
        latest_bearish_sweep=max(bearish, key=lambda event: event.swept_at, default=None),
        quality_flags=flags,
    )
