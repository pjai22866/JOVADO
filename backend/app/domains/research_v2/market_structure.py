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
from app.domains.research_v2.versions import MARKET_STRUCTURE_ENGINE_VERSION


class SwingLayer(StrEnum):
    INTERNAL = "INTERNAL"
    EXTERNAL = "EXTERNAL"


class SwingKind(StrEnum):
    HIGH = "HIGH"
    LOW = "LOW"


class SwingRelation(StrEnum):
    HH = "HH"
    HL = "HL"
    LH = "LH"
    LL = "LL"
    EH = "EH"
    EL = "EL"
    UNCLASSIFIED = "UNCLASSIFIED"


class StructureState(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    RANGE = "RANGE"
    TRANSITION = "TRANSITION"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class StructureBreakKind(StrEnum):
    BOS = "BOS"
    CHOCH = "CHOCH"


class StructureDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"


class WickBreachKind(StrEnum):
    ABOVE_HIGH = "ABOVE_HIGH"
    BELOW_LOW = "BELOW_LOW"


class DevelopingProbeState(StrEnum):
    CLOSE_ABOVE_PENDING = "CLOSE_ABOVE_PENDING"
    CLOSE_BELOW_PENDING = "CLOSE_BELOW_PENDING"
    PROBING_ABOVE = "PROBING_ABOVE"
    PROBING_BELOW = "PROBING_BELOW"
    NONE = "NONE"


class MarketStructureConfig(ContractModel):
    atr_period: int = Field(default=14, ge=2)
    minimum_history: int = Field(default=15, ge=7)
    internal_left_bars: int = Field(default=2, ge=1)
    internal_right_bars: int = Field(default=2, ge=1)
    external_reversal_atr: Decimal = Field(default=Decimal("1.50"), gt=0)
    equal_tolerance_atr: Decimal = Field(default=Decimal("0.10"), ge=0)
    break_buffer_atr: Decimal = Field(default=Decimal("0.10"), ge=0)
    max_swings_per_layer: int = Field(default=100, ge=10, le=500)
    max_events_per_layer: int = Field(default=100, ge=10, le=500)

    @model_validator(mode="after")
    def validate_config(self) -> MarketStructureConfig:
        pivot_history = self.internal_left_bars + self.internal_right_bars + 1
        if self.minimum_history < max(self.atr_period, pivot_history):
            raise ValueError("minimum_history must warm ATR and the internal pivot window")
        return self


DEFAULT_MARKET_STRUCTURE_CONFIG = MarketStructureConfig()


class SwingPoint(ContractModel):
    swing_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    layer: SwingLayer
    kind: SwingKind
    relation: SwingRelation
    origin_index: int = Field(ge=0)
    confirmed_index: int = Field(ge=0)
    origin_candle_id: str = Field(min_length=1, max_length=512)
    confirmation_candle_id: str = Field(min_length=1, max_length=512)
    occurred_at: datetime
    confirmed_at: datetime
    price: Decimal = Field(gt=0)
    atr14: Decimal | None = Field(default=None, ge=0)
    reversal_atr: Decimal | None = Field(default=None, ge=0)
    bars_to_confirm: int = Field(ge=0)
    decision_eligible: Literal[True] = True


class ProjectedExternalSwing(ContractModel):
    projection_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    kind: SwingKind
    origin_index: int = Field(ge=0)
    origin_candle_id: str = Field(min_length=1, max_length=512)
    occurred_at: datetime
    price: Decimal = Field(gt=0)
    atr14: Decimal | None = Field(default=None, ge=0)
    opposite_confirmation_price: Decimal | None = Field(default=None, gt=0)
    decision_eligible: Literal[False] = False
    message: str = "Projected external swing can move or disappear before reversal confirmation."


class StructureBreakEvent(ContractModel):
    event_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    layer: SwingLayer
    kind: StructureBreakKind
    direction: StructureDirection
    broken_swing_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    broken_level: Decimal = Field(gt=0)
    required_close: Decimal = Field(gt=0)
    actual_close: Decimal = Field(gt=0)
    event_candle_id: str = Field(min_length=1, max_length=512)
    confirmed_at: datetime
    atr14: Decimal = Field(ge=0)
    protected_swing_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    protected_level: Decimal | None = Field(default=None, gt=0)
    protected_invalidation_close: Decimal | None = Field(default=None, gt=0)
    decision_eligible: Literal[True] = True


class WickBreachEvidence(ContractModel):
    evidence_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    layer: SwingLayer
    kind: WickBreachKind
    reference_swing_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    reference_level: Decimal = Field(gt=0)
    buffered_boundary: Decimal = Field(gt=0)
    wick_price: Decimal = Field(gt=0)
    close: Decimal = Field(gt=0)
    candle_id: str = Field(min_length=1, max_length=512)
    observed_at: datetime
    decision_eligible: Literal[False] = False
    message: str = "Wick-only breach is liquidity evidence, not a confirmed structure break."


class DevelopingStructureProbe(ContractModel):
    timeframe: MarketTimeframe
    layer: SwingLayer
    state: DevelopingProbeState
    reference_swing_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    reference_level: Decimal | None = Field(default=None, gt=0)
    buffered_boundary: Decimal | None = Field(default=None, gt=0)
    observed_at: datetime
    decision_eligible: Literal[False] = False
    message: str = "Open candle cannot confirm BOS, CHOCH, or a swing."


class StructureLayerAssessment(ContractModel):
    layer: SwingLayer
    state: StructureState
    swings: tuple[SwingPoint, ...]
    latest_high: SwingPoint | None = None
    previous_high: SwingPoint | None = None
    latest_low: SwingPoint | None = None
    previous_low: SwingPoint | None = None
    events: tuple[StructureBreakEvent, ...] = ()
    latest_event: StructureBreakEvent | None = None
    wick_breaches: tuple[WickBreachEvidence, ...] = ()
    protected_high: SwingPoint | None = None
    protected_low: SwingPoint | None = None
    projected_external: ProjectedExternalSwing | None = None
    reason: str | None = None


class TimeframeMarketStructure(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    candles_used: int = Field(ge=0)
    required_candles: int = Field(ge=1)
    confirmed_through: datetime | None = None
    internal: StructureLayerAssessment | None = None
    external: StructureLayerAssessment | None = None
    developing_probes: tuple[DevelopingStructureProbe, ...] = ()
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_assessment(self) -> TimeframeMarketStructure:
        if self.status == DataStatus.READY:
            if self.internal is None or self.external is None or self.confirmed_through is None:
                raise ValueError("READY structure requires both layers and confirmed_through")
            if self.reason is not None:
                raise ValueError("READY structure cannot carry an unavailable reason")
        else:
            if self.internal is not None or self.external is not None or self.developing_probes:
                raise ValueError("non-READY structure cannot expose computed layers")
            if self.reason is None:
                raise ValueError("non-READY structure requires a reason")
        return self


class MarketStructureReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = MARKET_STRUCTURE_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeMarketStructure, ...]
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> MarketStructureReport:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("structure report must contain M, W, D, 1H, and 15m in order")
        ready_count = sum(item.status == DataStatus.READY for item in self.timeframes)
        expected = (
            SnapshotStatus.COMPLETE
            if ready_count == len(TIMEFRAME_ORDER)
            else SnapshotStatus.PARTIAL
            if ready_count
            else SnapshotStatus.UNAVAILABLE
        )
        if self.status != expected:
            raise ValueError(f"structure report status must be {expected}")
        return self


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _relation(
    kind: SwingKind,
    current_price: Decimal,
    prior_price: Decimal | None,
    atr: Decimal | None,
    config: MarketStructureConfig,
) -> SwingRelation:
    if prior_price is None:
        return SwingRelation.UNCLASSIFIED
    tolerance = (atr or Decimal("0")) * config.equal_tolerance_atr
    if abs(current_price - prior_price) <= tolerance:
        return SwingRelation.EH if kind == SwingKind.HIGH else SwingRelation.EL
    if kind == SwingKind.HIGH:
        return SwingRelation.HH if current_price > prior_price else SwingRelation.LH
    return SwingRelation.HL if current_price > prior_price else SwingRelation.LL


def _with_relations(
    points: list[SwingPoint],
    config: MarketStructureConfig,
) -> list[SwingPoint]:
    previous: dict[SwingKind, Decimal] = {}
    result: list[SwingPoint] = []
    for point in points:
        relation = _relation(
            point.kind,
            point.price,
            previous.get(point.kind),
            point.atr14,
            config,
        )
        result.append(point.model_copy(update={"relation": relation}))
        previous[point.kind] = point.price
    return result


def _internal_swings(
    candles: tuple[CanonicalCandle, ...],
    atr_series: list[float | None],
    config: MarketStructureConfig,
) -> tuple[list[SwingPoint], list[str]]:
    left = config.internal_left_bars
    right = config.internal_right_bars
    points: list[SwingPoint] = []
    flags: list[str] = []
    for index in range(left, len(candles) - right):
        candle = candles[index]
        left_slice = candles[index - left : index]
        right_slice = candles[index + 1 : index + right + 1]
        is_high = all(candle.high > item.high for item in left_slice) and all(
            candle.high >= item.high for item in right_slice
        )
        is_low = all(candle.low < item.low for item in left_slice) and all(
            candle.low <= item.low for item in right_slice
        )
        if is_high and is_low:
            flags.append(f"ambiguous_dual_pivot_ignored:{candle.candle_id}")
            continue
        if not is_high and not is_low:
            continue
        kind = SwingKind.HIGH if is_high else SwingKind.LOW
        confirmation_index = index + right
        atr = atr_series[index]
        if atr is None:
            atr = atr_series[confirmation_index]
        points.append(
            SwingPoint(
                swing_id=_stable_id(
                    MARKET_STRUCTURE_ENGINE_VERSION,
                    candle.timeframe,
                    SwingLayer.INTERNAL,
                    kind,
                    candle.candle_id,
                ),
                timeframe=candle.timeframe,
                layer=SwingLayer.INTERNAL,
                kind=kind,
                relation=SwingRelation.UNCLASSIFIED,
                origin_index=index,
                confirmed_index=confirmation_index,
                origin_candle_id=candle.candle_id,
                confirmation_candle_id=candles[confirmation_index].candle_id,
                occurred_at=candle.end_at,
                confirmed_at=candles[confirmation_index].end_at,
                price=candle.high if is_high else candle.low,
                atr14=rounded(atr) if atr is not None else None,
                bars_to_confirm=right,
            )
        )
    return _with_relations(points, config), flags


def _more_extreme(candidate: SwingPoint, point: SwingPoint) -> bool:
    if point.kind == SwingKind.HIGH:
        return point.price > candidate.price
    return point.price < candidate.price


def _external_swings(
    internal: list[SwingPoint],
    config: MarketStructureConfig,
) -> tuple[list[SwingPoint], ProjectedExternalSwing | None]:
    candidate: SwingPoint | None = None
    confirmed: list[SwingPoint] = []
    for point in internal:
        if candidate is None:
            candidate = point
            continue
        if point.kind == candidate.kind:
            if _more_extreme(candidate, point):
                candidate = point
            continue
        reference_atr = max(candidate.atr14 or Decimal("0"), point.atr14 or Decimal("0"))
        if reference_atr <= 0:
            continue
        reversal_atr = abs(point.price - candidate.price) / reference_atr
        if reversal_atr < config.external_reversal_atr:
            continue
        confirmed.append(
            SwingPoint(
                swing_id=_stable_id(
                    MARKET_STRUCTURE_ENGINE_VERSION,
                    point.timeframe,
                    SwingLayer.EXTERNAL,
                    candidate.kind,
                    candidate.origin_candle_id,
                    point.confirmation_candle_id,
                ),
                timeframe=point.timeframe,
                layer=SwingLayer.EXTERNAL,
                kind=candidate.kind,
                relation=SwingRelation.UNCLASSIFIED,
                origin_index=candidate.origin_index,
                confirmed_index=point.confirmed_index,
                origin_candle_id=candidate.origin_candle_id,
                confirmation_candle_id=point.confirmation_candle_id,
                occurred_at=candidate.occurred_at,
                confirmed_at=point.confirmed_at,
                price=candidate.price,
                atr14=candidate.atr14 or point.atr14,
                reversal_atr=rounded(float(reversal_atr)),
                bars_to_confirm=point.confirmed_index - candidate.origin_index,
            )
        )
        candidate = point

    projected = None
    if candidate is not None:
        opposite_price = None
        if candidate.atr14 is not None:
            distance = candidate.atr14 * config.external_reversal_atr
            opposite_price = (
                candidate.price - distance
                if candidate.kind == SwingKind.HIGH
                else candidate.price + distance
            )
            if opposite_price <= 0:
                opposite_price = None
        projected = ProjectedExternalSwing(
            projection_id=_stable_id(
                MARKET_STRUCTURE_ENGINE_VERSION,
                candidate.timeframe,
                "PROJECTED_EXTERNAL",
                candidate.swing_id,
            ),
            timeframe=candidate.timeframe,
            kind=candidate.kind,
            origin_index=candidate.origin_index,
            origin_candle_id=candidate.origin_candle_id,
            occurred_at=candidate.occurred_at,
            price=candidate.price,
            atr14=candidate.atr14,
            opposite_confirmation_price=opposite_price,
        )
    return _with_relations(confirmed, config), projected


def _layer_state(swings: list[SwingPoint]) -> StructureState:
    highs = [point for point in swings if point.kind == SwingKind.HIGH]
    lows = [point for point in swings if point.kind == SwingKind.LOW]
    if len(highs) < 2 or len(lows) < 2:
        return StructureState.INSUFFICIENT_DATA
    high_relation = highs[-1].relation
    low_relation = lows[-1].relation
    if high_relation == SwingRelation.HH and low_relation == SwingRelation.HL:
        return StructureState.BULLISH
    if high_relation == SwingRelation.LH and low_relation == SwingRelation.LL:
        return StructureState.BEARISH
    if high_relation == SwingRelation.EH or low_relation == SwingRelation.EL:
        return StructureState.RANGE
    return StructureState.TRANSITION


def _event(
    *,
    timeframe: MarketTimeframe,
    layer: SwingLayer,
    direction: StructureDirection,
    kind: StructureBreakKind,
    broken: SwingPoint,
    protected: SwingPoint | None,
    candle: CanonicalCandle,
    atr: float,
    required_close: float,
    config: MarketStructureConfig,
) -> StructureBreakEvent:
    protected_boundary = None
    if protected is not None:
        protected_boundary = (
            float(protected.price) - (atr * float(config.break_buffer_atr))
            if protected.kind == SwingKind.LOW
            else float(protected.price) + (atr * float(config.break_buffer_atr))
        )
    return StructureBreakEvent(
        event_id=_stable_id(
            MARKET_STRUCTURE_ENGINE_VERSION,
            timeframe,
            layer,
            kind,
            direction,
            broken.swing_id,
            candle.candle_id,
        ),
        timeframe=timeframe,
        layer=layer,
        kind=kind,
        direction=direction,
        broken_swing_id=broken.swing_id,
        broken_level=broken.price,
        required_close=rounded(required_close),
        actual_close=candle.close,
        event_candle_id=candle.candle_id,
        confirmed_at=candle.end_at,
        atr14=rounded(atr),
        protected_swing_id=protected.swing_id if protected else None,
        protected_level=protected.price if protected else None,
        protected_invalidation_close=(
            rounded(protected_boundary) if protected_boundary is not None else None
        ),
    )


def _events_and_wicks(
    candles: tuple[CanonicalCandle, ...],
    atr_series: list[float | None],
    swings: list[SwingPoint],
    layer: SwingLayer,
    config: MarketStructureConfig,
) -> tuple[list[StructureBreakEvent], list[WickBreachEvidence]]:
    by_confirmation: dict[int, list[SwingPoint]] = {}
    for point in swings:
        by_confirmation.setdefault(point.confirmed_index, []).append(point)
    active_high: SwingPoint | None = None
    active_low: SwingPoint | None = None
    broken: set[str] = set()
    wicked: set[str] = set()
    last_direction: StructureDirection | None = None
    events: list[StructureBreakEvent] = []
    wicks: list[WickBreachEvidence] = []

    for index, candle in enumerate(candles):
        for point in by_confirmation.get(index, []):
            if point.kind == SwingKind.HIGH:
                active_high = point
            else:
                active_low = point
        atr = atr_series[index]
        if atr is None:
            continue
        buffer = atr * float(config.break_buffer_atr)
        close = float(candle.close)

        if active_high is not None and active_high.swing_id not in broken:
            boundary = float(active_high.price) + buffer
            if close >= boundary:
                direction = StructureDirection.BULLISH
                event_kind = (
                    StructureBreakKind.BOS
                    if last_direction in {None, direction}
                    else StructureBreakKind.CHOCH
                )
                events.append(
                    _event(
                        timeframe=candle.timeframe,
                        layer=layer,
                        direction=direction,
                        kind=event_kind,
                        broken=active_high,
                        protected=active_low,
                        candle=candle,
                        atr=atr,
                        required_close=boundary,
                        config=config,
                    )
                )
                broken.add(active_high.swing_id)
                last_direction = direction
            elif float(candle.high) >= boundary and active_high.swing_id not in wicked:
                wicks.append(
                    WickBreachEvidence(
                        evidence_id=_stable_id(
                            MARKET_STRUCTURE_ENGINE_VERSION,
                            candle.timeframe,
                            layer,
                            "WICK_ABOVE",
                            active_high.swing_id,
                            candle.candle_id,
                        ),
                        timeframe=candle.timeframe,
                        layer=layer,
                        kind=WickBreachKind.ABOVE_HIGH,
                        reference_swing_id=active_high.swing_id,
                        reference_level=active_high.price,
                        buffered_boundary=rounded(boundary),
                        wick_price=candle.high,
                        close=candle.close,
                        candle_id=candle.candle_id,
                        observed_at=candle.end_at,
                    )
                )
                wicked.add(active_high.swing_id)

        if active_low is not None and active_low.swing_id not in broken:
            boundary = float(active_low.price) - buffer
            if boundary <= 0:
                continue
            if close <= boundary:
                direction = StructureDirection.BEARISH
                event_kind = (
                    StructureBreakKind.BOS
                    if last_direction in {None, direction}
                    else StructureBreakKind.CHOCH
                )
                events.append(
                    _event(
                        timeframe=candle.timeframe,
                        layer=layer,
                        direction=direction,
                        kind=event_kind,
                        broken=active_low,
                        protected=active_high,
                        candle=candle,
                        atr=atr,
                        required_close=boundary,
                        config=config,
                    )
                )
                broken.add(active_low.swing_id)
                last_direction = direction
            elif float(candle.low) <= boundary and active_low.swing_id not in wicked:
                wicks.append(
                    WickBreachEvidence(
                        evidence_id=_stable_id(
                            MARKET_STRUCTURE_ENGINE_VERSION,
                            candle.timeframe,
                            layer,
                            "WICK_BELOW",
                            active_low.swing_id,
                            candle.candle_id,
                        ),
                        timeframe=candle.timeframe,
                        layer=layer,
                        kind=WickBreachKind.BELOW_LOW,
                        reference_swing_id=active_low.swing_id,
                        reference_level=active_low.price,
                        buffered_boundary=rounded(boundary),
                        wick_price=candle.low,
                        close=candle.close,
                        candle_id=candle.candle_id,
                        observed_at=candle.end_at,
                    )
                )
                wicked.add(active_low.swing_id)
    return events, wicks


def _latest_pair(
    swings: list[SwingPoint], kind: SwingKind
) -> tuple[SwingPoint | None, SwingPoint | None]:
    matching = [point for point in swings if point.kind == kind]
    return (
        matching[-1] if matching else None,
        matching[-2] if len(matching) >= 2 else None,
    )


def _layer_assessment(
    *,
    candles: tuple[CanonicalCandle, ...],
    atr_series: list[float | None],
    points: list[SwingPoint],
    layer: SwingLayer,
    projected: ProjectedExternalSwing | None,
    config: MarketStructureConfig,
) -> StructureLayerAssessment:
    # Retention limits apply to presentation, not to the causal event replay.
    # Dropping earlier swings first resets last_direction and can turn a
    # historical CHOCH into BOS as newer swings push it out of the window.
    events, wicks = _events_and_wicks(candles, atr_series, points, layer, config)
    points = points[-config.max_swings_per_layer :]
    events = events[-config.max_events_per_layer :]
    wicks = wicks[-config.max_events_per_layer :]
    latest_high, previous_high = _latest_pair(points, SwingKind.HIGH)
    latest_low, previous_low = _latest_pair(points, SwingKind.LOW)
    latest_event = events[-1] if events else None
    by_id = {point.swing_id: point for point in points}
    protected = (
        by_id.get(latest_event.protected_swing_id)
        if latest_event is not None and latest_event.protected_swing_id is not None
        else None
    )
    protected_high = protected if protected and protected.kind == SwingKind.HIGH else None
    protected_low = protected if protected and protected.kind == SwingKind.LOW else None
    state = _layer_state(points)
    return StructureLayerAssessment(
        layer=layer,
        state=state,
        swings=tuple(points),
        latest_high=latest_high,
        previous_high=previous_high,
        latest_low=latest_low,
        previous_low=previous_low,
        events=tuple(events),
        latest_event=latest_event,
        wick_breaches=tuple(wicks),
        protected_high=protected_high,
        protected_low=protected_low,
        projected_external=projected,
        reason=(
            "requires at least two confirmed swing highs and lows"
            if state == StructureState.INSUFFICIENT_DATA
            else None
        ),
    )


def _developing_probe(
    frame: TimeframeSnapshot,
    layer: StructureLayerAssessment,
    atr: float,
    config: MarketStructureConfig,
) -> DevelopingStructureProbe | None:
    candle = frame.developing_candle
    if candle is None:
        return None
    buffer = atr * float(config.break_buffer_atr)
    latest_high = layer.latest_high
    latest_low = layer.latest_low
    state = DevelopingProbeState.NONE
    reference: SwingPoint | None = None
    boundary: float | None = None
    if latest_high is not None:
        high_boundary = float(latest_high.price) + buffer
        if float(candle.close) >= high_boundary:
            state = DevelopingProbeState.CLOSE_ABOVE_PENDING
            reference = latest_high
            boundary = high_boundary
        elif float(candle.high) >= high_boundary:
            state = DevelopingProbeState.PROBING_ABOVE
            reference = latest_high
            boundary = high_boundary
    if state == DevelopingProbeState.NONE and latest_low is not None:
        low_boundary = float(latest_low.price) - buffer
        if low_boundary > 0 and float(candle.close) <= low_boundary:
            state = DevelopingProbeState.CLOSE_BELOW_PENDING
            reference = latest_low
            boundary = low_boundary
        elif low_boundary > 0 and float(candle.low) <= low_boundary:
            state = DevelopingProbeState.PROBING_BELOW
            reference = latest_low
            boundary = low_boundary
    return DevelopingStructureProbe(
        timeframe=frame.timeframe,
        layer=layer.layer,
        state=state,
        reference_swing_id=reference.swing_id if reference else None,
        reference_level=reference.price if reference else None,
        buffered_boundary=rounded(boundary) if boundary is not None else None,
        observed_at=candle.observed_at,
    )


def _unavailable(
    frame: TimeframeSnapshot,
    config: MarketStructureConfig,
    reason: str,
    *,
    status: DataStatus = DataStatus.INSUFFICIENT_DATA,
) -> TimeframeMarketStructure:
    return TimeframeMarketStructure(
        timeframe=frame.timeframe,
        status=status,
        candles_used=len(frame.confirmed_candles),
        required_candles=config.minimum_history,
        confirmed_through=frame.confirmed_through,
        quality_flags=frame.quality_flags,
        reason=reason,
    )


def analyze_timeframe_market_structure(
    frame: TimeframeSnapshot,
    config: MarketStructureConfig = DEFAULT_MARKET_STRUCTURE_CONFIG,
) -> TimeframeMarketStructure:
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
    atr_series = wilder_average(true_ranges(candles), config.atr_period)
    internal_points, pivot_flags = _internal_swings(candles, atr_series, config)
    external_points, projected = _external_swings(internal_points, config)
    internal = _layer_assessment(
        candles=candles,
        atr_series=atr_series,
        points=internal_points,
        layer=SwingLayer.INTERNAL,
        projected=None,
        config=config,
    )
    external = _layer_assessment(
        candles=candles,
        atr_series=atr_series,
        points=external_points,
        layer=SwingLayer.EXTERNAL,
        projected=projected,
        config=config,
    )
    final_atr = atr_series[-1] or 0.0
    probes = tuple(
        probe
        for probe in (
            _developing_probe(frame, internal, final_atr, config),
            _developing_probe(frame, external, final_atr, config),
        )
        if probe is not None
    )
    return TimeframeMarketStructure(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        candles_used=len(candles),
        required_candles=config.minimum_history,
        confirmed_through=frame.confirmed_through,
        internal=internal,
        external=external,
        developing_probes=probes,
        quality_flags=tuple((*frame.quality_flags, *pivot_flags)),
    )


def analyze_market_structure(
    snapshot: CanonicalMarketSnapshot,
    config: MarketStructureConfig = DEFAULT_MARKET_STRUCTURE_CONFIG,
) -> MarketStructureReport:
    assessments = tuple(
        analyze_timeframe_market_structure(frame, config) for frame in snapshot.timeframes
    )
    ready_count = sum(item.status == DataStatus.READY for item in assessments)
    status = (
        SnapshotStatus.COMPLETE
        if ready_count == len(TIMEFRAME_ORDER)
        else SnapshotStatus.PARTIAL
        if ready_count
        else SnapshotStatus.UNAVAILABLE
    )
    report_id = _stable_id(MARKET_STRUCTURE_ENGINE_VERSION, snapshot.snapshot_id)
    quality_flags: list[str] = []
    if status != SnapshotStatus.COMPLETE:
        quality_flags.append(f"timeframe_coverage:{ready_count}/{len(TIMEFRAME_ORDER)}")
    if snapshot.status != SnapshotStatus.COMPLETE:
        quality_flags.append(f"source_snapshot:{snapshot.status}")
    return MarketStructureReport(
        report_id=report_id,
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        timeframes=assessments,
        quality_flags=tuple(quality_flags),
    )

