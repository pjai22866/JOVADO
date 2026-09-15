from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.candle_formations import (
    CandleFormationReport,
    CandlePattern,
    PatternMatch,
    InsideRelationship,
    analyze_candle_formations,
)
from app.domains.research_v2.contracts import (
    CanonicalMarketSnapshot,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    SnapshotStatus,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.fair_value_gaps import (
    FairValueGapReport,
    FvgDirection,
    FvgLifecycle,
    analyze_fair_value_gaps,
)
from app.domains.research_v2.indicators import rounded, true_ranges, wilder_average, wilder_rsi
from app.domains.research_v2.liquidity import (
    LiquidityReport,
    SweepDirection,
    analyze_liquidity,
)
from app.domains.research_v2.market_structure import (
    MarketStructureReport,
    StructureState,
    analyze_market_structure,
)
from app.domains.research_v2.order_blocks import (
    OrderBlockDirection,
    OrderBlockLifecycle,
    OrderBlockReport,
    analyze_order_blocks,
)
from app.domains.research_v2.support_resistance import (
    LevelHierarchy,
    LevelLifecycle,
    LevelRole,
    LevelZone,
    SupportResistanceReport,
    analyze_support_resistance,
)
from app.domains.research_v2.versions import CANDLE_CONFIRMATION_ENGINE_VERSION


class ConfirmationDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"


class ConfirmationStatus(StrEnum):
    RAW = "RAW"
    CONTEXT_ALIGNED = "CONTEXT_ALIGNED"
    TRIGGER_PENDING = "TRIGGER_PENDING"
    ACTIVATED = "ACTIVATED"
    CONFIRMED = "CONFIRMED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"


class SupportQuality(StrEnum):
    NONE = "NONE"
    VALID = "VALID"
    STRONG = "STRONG"


class MotherBarCharacter(StrEnum):
    REJECTION_MOTHER = "REJECTION_MOTHER"
    NEUTRAL_MOTHER = "NEUTRAL_MOTHER"
    BEARISH_PRESSURE_MOTHER = "BEARISH_PRESSURE_MOTHER"


class DivergenceType(StrEnum):
    REGULAR_BULLISH = "REGULAR_BULLISH"
    HIDDEN_BULLISH = "HIDDEN_BULLISH"
    REGULAR_BEARISH = "REGULAR_BEARISH"
    HIDDEN_BEARISH = "HIDDEN_BEARISH"


class CandleConfirmationConfig(ContractModel):
    atr_period: int = Field(default=14, ge=2)
    execution_timeframes: tuple[MarketTimeframe, ...] = (
        MarketTimeframe.HOURLY,
        MarketTimeframe.FIFTEEN_MINUTES,
    )
    support_timeframes: tuple[MarketTimeframe, ...] = (
        MarketTimeframe.MONTHLY,
        MarketTimeframe.WEEKLY,
        MarketTimeframe.DAILY,
    )
    minimum_mother_range_atr: Decimal = Field(default=Decimal("1.25"), gt=0)
    support_proximity_atr: Decimal = Field(default=Decimal("0.25"), ge=0)
    activation_buffer_atr: Decimal = Field(default=Decimal("0.05"), ge=0)
    invalidation_buffer_atr: Decimal = Field(default=Decimal("0.05"), ge=0)
    maximum_inside_bars: int = Field(default=6, ge=2, le=12)
    activation_window_bars: int = Field(default=4, ge=1, le=12)
    divergence_pivot_left: int = Field(default=2, ge=1, le=5)
    divergence_pivot_right: int = Field(default=2, ge=1, le=5)
    divergence_lookback_bars: int = Field(default=60, ge=10, le=250)
    divergence_alignment_bars: int = Field(default=3, ge=0, le=10)
    minimum_rsi_delta: Decimal = Field(default=Decimal("2.0"), ge=0)
    rsi_period: int = Field(default=14, ge=2)

    @model_validator(mode="after")
    def validate_timeframes(self) -> CandleConfirmationConfig:
        if not self.execution_timeframes or not self.support_timeframes:
            raise ValueError("execution and support timeframes cannot be empty")
        if len(set(self.execution_timeframes)) != len(self.execution_timeframes):
            raise ValueError("execution timeframes must be unique")
        return self


DEFAULT_CANDLE_CONFIRMATION_CONFIG = CandleConfirmationConfig()


class RsiDivergenceEvidence(ContractModel):
    divergence_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    kind: DivergenceType
    previous_index: int = Field(ge=0)
    current_index: int = Field(ge=0)
    previous_candle_id: str = Field(min_length=1, max_length=512)
    current_candle_id: str = Field(min_length=1, max_length=512)
    previous_price: Decimal = Field(gt=0)
    current_price: Decimal = Field(gt=0)
    previous_rsi14: Decimal = Field(ge=0, le=100)
    current_rsi14: Decimal = Field(ge=0, le=100)
    occurred_at: datetime
    confirmed_at: datetime
    decision_eligible: Literal[False] = False


class SupportContext(ContractModel):
    zone_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    lower: Decimal = Field(gt=0)
    upper: Decimal = Field(gt=0)
    lifecycle: LevelLifecycle
    hierarchy: LevelHierarchy
    quality: SupportQuality
    invalidation_close: Decimal = Field(gt=0)
    confluence_timeframes: tuple[MarketTimeframe, ...] = ()
    strong_reactions: int = Field(ge=0)
    wick_sweep_reclaims: int = Field(ge=0)


class SupportCompressionSetup(ContractModel):
    setup_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    name: Literal["HTF_SUPPORT_MOTHER_BAR_COMPRESSION"] = "HTF_SUPPORT_MOTHER_BAR_COMPRESSION"
    display_name: Literal["Strong Support Compression"] = "Strong Support Compression"
    direction: Literal[ConfirmationDirection.BULLISH] = ConfirmationDirection.BULLISH
    timeframe: MarketTimeframe
    status: ConfirmationStatus
    pattern_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    mother_candle_id: str = Field(min_length=1, max_length=512)
    mother_index: int = Field(ge=0)
    mother_character: MotherBarCharacter
    mother_range_atr: Decimal | None = Field(default=None, ge=0)
    inside_count: int = Field(ge=2)
    support_quality: SupportQuality
    support_contexts: tuple[SupportContext, ...] = ()
    primary_support_zone_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    rsi_divergence: RsiDivergenceEvidence | None = None
    rsi_reclaimed_40: bool = False
    internal_structure: StructureState | None = None
    external_structure: StructureState | None = None
    liquidity_event_ids: tuple[str, ...] = ()
    order_block_ids: tuple[str, ...] = ()
    fvg_ids: tuple[str, ...] = ()
    early_activation_close: Decimal = Field(gt=0)
    strong_activation_close: Decimal = Field(gt=0)
    formation_invalidation_close: Decimal = Field(gt=0)
    structural_invalidation_close: Decimal | None = Field(default=None, gt=0)
    activated_at: datetime | None = None
    failed_at: datetime | None = None
    expires_after_index: int = Field(ge=0)
    evidence: tuple[str, ...] = ()
    missing_requirements: tuple[str, ...] = ()
    decision_eligible: Literal[False] = False

    @model_validator(mode="after")
    def validate_lifecycle(self) -> SupportCompressionSetup:
        if self.status in {ConfirmationStatus.ACTIVATED, ConfirmationStatus.CONFIRMED}:
            if self.activated_at is None or self.failed_at is not None:
                raise ValueError("active confirmation requires activated_at only")
        elif self.status == ConfirmationStatus.FAILED:
            if self.failed_at is None or self.activated_at is not None:
                raise ValueError("failed confirmation requires failed_at only")
        elif self.activated_at is not None or self.failed_at is not None:
            raise ValueError("pending/raw setup cannot carry terminal timestamps")
        return self


class TimeframeCandleConfirmation(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    confirmed_through: datetime | None = None
    divergences: tuple[RsiDivergenceEvidence, ...] = ()
    support_compressions: tuple[SupportCompressionSetup, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False


class CandleConfirmationReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = CANDLE_CONFIRMATION_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    formation_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    structure_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    level_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    liquidity_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    fvg_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    order_block_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeCandleConfirmation, ...]
    latest_support_compression: SupportCompressionSetup | None = None
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> CandleConfirmationReport:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("confirmation report must contain canonical timeframe order")
        return self


_INACTIVE_LEVELS = {
    LevelLifecycle.BROKEN,
    LevelLifecycle.ROLE_FLIP_PENDING,
    LevelLifecycle.RETIRED,
}
_INACTIVE_FVGS = {FvgLifecycle.FILLED, FvgLifecycle.INVERTED}
_INACTIVE_BLOCKS = {OrderBlockLifecycle.INVALIDATED, OrderBlockLifecycle.ROLE_FLIPPED}


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _pivots(values: list[float], left: int, right: int, *, high: bool) -> list[int]:
    result: list[int] = []
    for index in range(left, len(values) - right):
        before = values[index - left : index]
        after = values[index + 1 : index + 1 + right]
        value = values[index]
        if high:
            if value > max(before) and value >= max(after):
                result.append(index)
        elif value < min(before) and value <= min(after):
            result.append(index)
    return result


def detect_rsi_divergences(
    frame: TimeframeSnapshot,
    config: CandleConfirmationConfig = DEFAULT_CANDLE_CONFIRMATION_CONFIG,
) -> tuple[RsiDivergenceEvidence, ...]:
    candles = frame.confirmed_candles
    if frame.status != DataStatus.READY or len(candles) <= config.rsi_period + config.divergence_pivot_right:
        return ()
    rsi = wilder_rsi([float(candle.close) for candle in candles], config.rsi_period)
    lows = _pivots([float(candle.low) for candle in candles], config.divergence_pivot_left, config.divergence_pivot_right, high=False)
    highs = _pivots([float(candle.high) for candle in candles], config.divergence_pivot_left, config.divergence_pivot_right, high=True)
    cutoff = max(0, len(candles) - config.divergence_lookback_bars)
    result: list[RsiDivergenceEvidence] = []

    def append_pair(previous: int, current: int, kind: DivergenceType, *, use_high: bool) -> None:
        previous_rsi, current_rsi = rsi[previous], rsi[current]
        if previous_rsi is None or current_rsi is None:
            return
        price_field = "high" if use_high else "low"
        previous_price = getattr(candles[previous], price_field)
        current_price = getattr(candles[current], price_field)
        result.append(
            RsiDivergenceEvidence(
                divergence_id=_stable_id(CANDLE_CONFIRMATION_ENGINE_VERSION, frame.timeframe, kind, candles[previous].candle_id, candles[current].candle_id),
                timeframe=frame.timeframe,
                kind=kind,
                previous_index=previous,
                current_index=current,
                previous_candle_id=candles[previous].candle_id,
                current_candle_id=candles[current].candle_id,
                previous_price=previous_price,
                current_price=current_price,
                previous_rsi14=rounded(previous_rsi),
                current_rsi14=rounded(current_rsi),
                occurred_at=candles[current].start_at,
                confirmed_at=candles[current + config.divergence_pivot_right].end_at,
            )
        )

    for previous, current in zip([item for item in lows if item >= cutoff], [item for item in lows if item >= cutoff][1:]):
        if rsi[previous] is None or rsi[current] is None:
            continue
        rsi_change = float(rsi[current] - rsi[previous])
        if candles[current].low < candles[previous].low and rsi_change >= float(config.minimum_rsi_delta):
            append_pair(previous, current, DivergenceType.REGULAR_BULLISH, use_high=False)
        elif candles[current].low > candles[previous].low and rsi_change <= -float(config.minimum_rsi_delta):
            append_pair(previous, current, DivergenceType.HIDDEN_BULLISH, use_high=False)
    for previous, current in zip([item for item in highs if item >= cutoff], [item for item in highs if item >= cutoff][1:]):
        if rsi[previous] is None or rsi[current] is None:
            continue
        rsi_change = float(rsi[current] - rsi[previous])
        if candles[current].high > candles[previous].high and rsi_change <= -float(config.minimum_rsi_delta):
            append_pair(previous, current, DivergenceType.REGULAR_BEARISH, use_high=True)
        elif candles[current].high < candles[previous].high and rsi_change >= float(config.minimum_rsi_delta):
            append_pair(previous, current, DivergenceType.HIDDEN_BEARISH, use_high=True)
    return tuple(result)


def _support_quality(zone: LevelZone) -> SupportQuality:
    if (
        zone.hierarchy == LevelHierarchy.HTF_MAJOR
        or len(zone.confluence_timeframes) >= 2
        or zone.strong_reactions > 0
        or zone.wick_sweep_reclaims > 0
    ):
        return SupportQuality.STRONG
    return SupportQuality.VALID


def _support_contexts(
    mother_low: float,
    mother_high: float,
    atr: float,
    levels: SupportResistanceReport,
    config: CandleConfirmationConfig,
) -> tuple[SupportContext, ...]:
    proximity = atr * float(config.support_proximity_atr)
    contexts: list[SupportContext] = []
    for level_map in levels.timeframes:
        if level_map.timeframe not in config.support_timeframes:
            continue
        for zone in level_map.zones:
            if zone.current_role != LevelRole.SUPPORT or zone.lifecycle in _INACTIVE_LEVELS or zone.invalidation_close is None:
                continue
            if mother_high < float(zone.lower) - proximity or mother_low > float(zone.upper) + proximity:
                continue
            contexts.append(
                SupportContext(
                    zone_id=zone.zone_id,
                    timeframe=zone.timeframe,
                    lower=zone.lower,
                    upper=zone.upper,
                    lifecycle=zone.lifecycle,
                    hierarchy=zone.hierarchy,
                    quality=_support_quality(zone),
                    invalidation_close=zone.invalidation_close,
                    confluence_timeframes=zone.confluence_timeframes,
                    strong_reactions=zone.strong_reactions,
                    wick_sweep_reclaims=zone.wick_sweep_reclaims,
                )
            )
    quality_rank = {SupportQuality.STRONG: 0, SupportQuality.VALID: 1, SupportQuality.NONE: 2}
    timeframe_rank = {item: index for index, item in enumerate(TIMEFRAME_ORDER)}
    return tuple(sorted(contexts, key=lambda item: (quality_rank[item.quality], timeframe_rank[item.timeframe], item.lower, item.zone_id)))


def _mother_character(mother, context: SupportContext | None) -> MotherBarCharacter:
    total = float(mother.high - mother.low)
    if total <= 0:
        return MotherBarCharacter.NEUTRAL_MOTHER
    body_low = min(float(mother.open), float(mother.close))
    lower_wick = body_low - float(mother.low)
    close_location = (float(mother.close) - float(mother.low)) / total
    reclaim = context is not None and float(mother.low) < float(context.lower) and float(mother.close) >= float(context.lower)
    if close_location >= 0.60 and (lower_wick / total >= 0.25 or reclaim):
        return MotherBarCharacter.REJECTION_MOTHER
    if close_location <= 0.35:
        return MotherBarCharacter.BEARISH_PRESSURE_MOTHER
    return MotherBarCharacter.NEUTRAL_MOTHER


def _rsi_reclaimed_40(frame: TimeframeSnapshot, end_index: int, config: CandleConfirmationConfig) -> bool:
    rsi = wilder_rsi([float(candle.close) for candle in frame.confirmed_candles], config.rsi_period)
    start = max(config.rsi_period, end_index - 4)
    for previous, current in zip(rsi[start:end_index], rsi[start + 1 : end_index + 1]):
        if previous is not None and current is not None and previous <= 40 < current:
            return True
    return False


def _linked_context_ids(pattern: PatternMatch, frame, liquidity, fvgs, blocks) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    mother = frame.confirmed_candles[pattern.mother_index]
    low, high = mother.low, mother.high
    liquidity_ids = tuple(
        pool.event.event_id
        for pool in liquidity.pools
        if pool.event is not None
        and pool.event.direction == SweepDirection.BULLISH
        and pattern.mother_index - 3 <= pool.event.sweep_index <= pattern.end_index
    )
    fvg_ids = tuple(
        gap.gap_id
        for gap in fvgs.gaps
        if gap.direction == FvgDirection.BULLISH
        and gap.lifecycle not in _INACTIVE_FVGS
        and gap.lower <= high
        and gap.upper >= low
    )
    block_ids = tuple(
        block.block_id
        for block in blocks.blocks
        if block.direction == OrderBlockDirection.BULLISH
        and block.lifecycle not in _INACTIVE_BLOCKS
        and block.full_lower <= high
        and block.full_upper >= low
    )
    return liquidity_ids, block_ids, fvg_ids


def _build_support_compression(
    pattern: PatternMatch,
    frame: TimeframeSnapshot,
    atrs: list[float | None],
    divergences: tuple[RsiDivergenceEvidence, ...],
    levels: SupportResistanceReport,
    structure,
    liquidity,
    fvgs,
    blocks,
    config: CandleConfirmationConfig,
) -> SupportCompressionSetup:
    assert pattern.mother_index is not None and pattern.inside_count is not None
    candles = frame.confirmed_candles
    mother = candles[pattern.mother_index]
    atr = atrs[pattern.mother_index] or atrs[pattern.end_index] or float(mother.high - mother.low)
    range_atr = float(mother.high - mother.low) / atr if atr > 0 else None
    supports = _support_contexts(float(mother.low), float(mother.high), atr, levels, config)
    primary = supports[0] if supports else None
    support_quality = primary.quality if primary else SupportQuality.NONE
    character = _mother_character(mother, primary)
    aligned = [
        item
        for item in divergences
        if item.kind == DivergenceType.REGULAR_BULLISH
        and pattern.mother_index - config.divergence_alignment_bars <= item.current_index <= pattern.end_index
    ]
    divergence = aligned[-1] if aligned else None
    buffer = atr * float(config.activation_buffer_atr)
    early = max(float(candles[index].high) for index in range(pattern.mother_index + 1, pattern.end_index + 1)) + buffer
    strong = float(mother.high) + buffer
    invalidation = float(mother.low) - atr * float(config.invalidation_buffer_atr)
    expires_after = pattern.end_index + config.activation_window_bars
    activated_at = failed_at = None
    strong_activated = early_activated = False
    for index in range(pattern.end_index + 1, min(len(candles), expires_after + 1)):
        close = float(candles[index].close)
        if close < invalidation or (primary is not None and close < float(primary.invalidation_close)):
            failed_at = candles[index].end_at
            break
        if close > strong:
            strong_activated = True
            activated_at = candles[index].end_at
            break
        if close > early:
            early_activated = True
            activated_at = candles[index].end_at
            break

    missing: list[str] = []
    if range_atr is None or range_atr < float(config.minimum_mother_range_atr):
        missing.append("mother_range_below_1.25_atr")
    if support_quality == SupportQuality.NONE:
        missing.append("no_htf_support_context")
    elif support_quality != SupportQuality.STRONG:
        missing.append("support_not_strong")
    if character != MotherBarCharacter.REJECTION_MOTHER:
        missing.append("mother_bar_lacks_bullish_rejection")
    if pattern.inside_count > config.maximum_inside_bars:
        missing.append("compression_stale")
    if pattern.inside_relationship != InsideRelationship.STRICT:
        missing.append("inside_bars_touch_mother_boundary")
    if divergence is None:
        missing.append("no_aligned_regular_bullish_rsi_divergence")
    prerequisites = not missing
    if failed_at is not None:
        status = ConfirmationStatus.FAILED
    elif pattern.inside_count > config.maximum_inside_bars or (len(candles) - 1 > expires_after and activated_at is None):
        status = ConfirmationStatus.EXPIRED
        activated_at = None
    elif not supports:
        status = ConfirmationStatus.RAW
    elif not prerequisites:
        status = ConfirmationStatus.CONTEXT_ALIGNED
    elif strong_activated:
        status = ConfirmationStatus.CONFIRMED
    elif early_activated:
        status = ConfirmationStatus.ACTIVATED
    else:
        status = ConfirmationStatus.TRIGGER_PENDING

    # A price crossing an activation threshold is only terminal evidence when
    # every contextual prerequisite is present.  Raw/context-aligned patterns
    # keep the threshold as a visible level, but cannot claim activation time.
    if status not in {ConfirmationStatus.ACTIVATED, ConfirmationStatus.CONFIRMED}:
        activated_at = None
    if status != ConfirmationStatus.FAILED:
        failed_at = None

    liquidity_ids, block_ids, fvg_ids = _linked_context_ids(pattern, frame, liquidity, fvgs, blocks)
    evidence = [f"{pattern.inside_count} candles remain inside the confirmed mother range"]
    if primary:
        evidence.append(f"mother candle overlaps {primary.timeframe.value} support {primary.lower}-{primary.upper}")
    if divergence:
        evidence.append("confirmed regular bullish RSI divergence aligns with the formation")
    if liquidity_ids:
        evidence.append("bullish liquidity sweep is linked to the formation window")
    if block_ids:
        evidence.append("active bullish order block overlaps the mother range")
    if fvg_ids:
        evidence.append("active bullish FVG overlaps the mother range")
    if _rsi_reclaimed_40(frame, pattern.end_index, config):
        evidence.append("RSI reclaimed 40 during the formation")
    internal = structure.internal.state if structure.internal is not None else None
    external = structure.external.state if structure.external is not None else None
    return SupportCompressionSetup(
        setup_id=_stable_id(CANDLE_CONFIRMATION_ENGINE_VERSION, pattern.pattern_id, primary.zone_id if primary else "no-support", divergence.divergence_id if divergence else "no-divergence"),
        timeframe=frame.timeframe,
        status=status,
        pattern_id=pattern.pattern_id,
        mother_candle_id=mother.candle_id,
        mother_index=pattern.mother_index,
        mother_character=character,
        mother_range_atr=None if range_atr is None else rounded(range_atr),
        inside_count=pattern.inside_count,
        support_quality=support_quality,
        support_contexts=supports,
        primary_support_zone_id=primary.zone_id if primary else None,
        rsi_divergence=divergence,
        rsi_reclaimed_40=_rsi_reclaimed_40(frame, pattern.end_index, config),
        internal_structure=internal,
        external_structure=external,
        liquidity_event_ids=liquidity_ids,
        order_block_ids=block_ids,
        fvg_ids=fvg_ids,
        early_activation_close=rounded(early),
        strong_activation_close=rounded(strong),
        formation_invalidation_close=rounded(invalidation),
        structural_invalidation_close=primary.invalidation_close if primary else None,
        activated_at=activated_at,
        failed_at=failed_at,
        expires_after_index=expires_after,
        evidence=tuple(evidence),
        missing_requirements=tuple(missing),
    )


def analyze_candle_confirmation(
    snapshot: CanonicalMarketSnapshot,
    config: CandleConfirmationConfig = DEFAULT_CANDLE_CONFIRMATION_CONFIG,
    formations: CandleFormationReport | None = None,
    structure: MarketStructureReport | None = None,
    levels: SupportResistanceReport | None = None,
    liquidity: LiquidityReport | None = None,
    fvgs: FairValueGapReport | None = None,
    order_blocks: OrderBlockReport | None = None,
) -> CandleConfirmationReport:
    formations = formations or analyze_candle_formations(snapshot)
    structure = structure or analyze_market_structure(snapshot)
    levels = levels or analyze_support_resistance(snapshot, structure=structure)
    liquidity = liquidity or analyze_liquidity(snapshot, structure=structure, levels=levels)
    fvgs = fvgs or analyze_fair_value_gaps(snapshot)
    order_blocks = order_blocks or analyze_order_blocks(snapshot, structure=structure, fvgs=fvgs, liquidity=liquidity)
    dependencies = (formations, structure, levels, liquidity, fvgs, order_blocks)
    if any(report.snapshot_id != snapshot.snapshot_id for report in dependencies):
        raise ValueError("all candle-confirmation dependencies must belong to the supplied snapshot")
    if liquidity.structure_report_id != structure.report_id or liquidity.level_report_id != levels.report_id:
        raise ValueError("liquidity report does not match supplied structure and levels")
    if order_blocks.structure_report_id != structure.report_id or order_blocks.fvg_report_id != fvgs.report_id or order_blocks.liquidity_report_id != liquidity.report_id:
        raise ValueError("order-block report does not match supplied dependencies")

    formation_maps = {item.timeframe: item for item in formations.timeframes}
    structure_maps = {item.timeframe: item for item in structure.timeframes}
    liquidity_maps = {item.timeframe: item for item in liquidity.timeframes}
    fvg_maps = {item.timeframe: item for item in fvgs.timeframes}
    block_maps = {item.timeframe: item for item in order_blocks.timeframes}
    results: list[TimeframeCandleConfirmation] = []
    for frame in snapshot.timeframes:
        if frame.status != DataStatus.READY:
            results.append(TimeframeCandleConfirmation(timeframe=frame.timeframe, status=frame.status, confirmed_through=frame.confirmed_through, reason=frame.reason or "timeframe unavailable"))
            continue
        divergences = detect_rsi_divergences(frame, config)
        setups: tuple[SupportCompressionSetup, ...] = ()
        if frame.timeframe in config.execution_timeframes and structure_maps[frame.timeframe].status == DataStatus.READY:
            atrs = wilder_average(true_ranges(frame.confirmed_candles), config.atr_period)
            patterns = [item for item in formation_maps[frame.timeframe].patterns if item.pattern == CandlePattern.MOTHER_BAR_COMPRESSION]
            setups = tuple(
                _build_support_compression(item, frame, atrs, divergences, levels, structure_maps[frame.timeframe], liquidity_maps[frame.timeframe], fvg_maps[frame.timeframe], block_maps[frame.timeframe], config)
                for item in patterns
            )
        results.append(TimeframeCandleConfirmation(timeframe=frame.timeframe, status=DataStatus.READY, confirmed_through=frame.confirmed_through, divergences=divergences, support_compressions=setups))

    ready = sum(item.status == DataStatus.READY for item in results)
    status = SnapshotStatus.COMPLETE if ready == len(TIMEFRAME_ORDER) else SnapshotStatus.PARTIAL if ready else SnapshotStatus.UNAVAILABLE
    all_setups = [setup for item in results for setup in item.support_compressions]
    latest = max(all_setups, key=lambda item: (snapshot.timeframes[TIMEFRAME_ORDER.index(item.timeframe)].confirmed_candles[item.mother_index].end_at, item.setup_id), default=None)
    flags: list[str] = []
    if status != SnapshotStatus.COMPLETE:
        flags.append(f"timeframe_coverage:{ready}/{len(TIMEFRAME_ORDER)}")
    if not all_setups:
        flags.append("no_mother_bar_compression_detected")
    return CandleConfirmationReport(
        report_id=_stable_id(CANDLE_CONFIRMATION_ENGINE_VERSION, snapshot.snapshot_id, *(report.report_id for report in dependencies)),
        snapshot_id=snapshot.snapshot_id,
        formation_report_id=formations.report_id,
        structure_report_id=structure.report_id,
        level_report_id=levels.report_id,
        liquidity_report_id=liquidity.report_id,
        fvg_report_id=fvgs.report_id,
        order_block_report_id=order_blocks.report_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        timeframes=tuple(results),
        latest_support_compression=latest,
        quality_flags=tuple(flags),
    )
