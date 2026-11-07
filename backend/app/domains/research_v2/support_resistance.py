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
from app.domains.research_v2.versions import SUPPORT_RESISTANCE_ENGINE_VERSION


class LevelRole(StrEnum):
    SUPPORT = "SUPPORT"
    RESISTANCE = "RESISTANCE"


class LevelHierarchy(StrEnum):
    HTF_MAJOR = "HTF_MAJOR"
    TIMEFRAME_MAJOR = "TIMEFRAME_MAJOR"
    TACTICAL = "TACTICAL"


class LevelSourceKind(StrEnum):
    EXTERNAL_SWING = "EXTERNAL_SWING"
    INTERNAL_SWING = "INTERNAL_SWING"
    PRIOR_PERIOD_HIGH = "PRIOR_PERIOD_HIGH"
    PRIOR_PERIOD_LOW = "PRIOR_PERIOD_LOW"


class LevelLifecycle(StrEnum):
    FRESH = "FRESH"
    TESTING = "TESTING"
    HELD = "HELD"
    ESTABLISHED = "ESTABLISHED"
    WEAKENING = "WEAKENING"
    BREAK_PENDING = "BREAK_PENDING"
    BROKEN = "BROKEN"
    ROLE_FLIP_PENDING = "ROLE_FLIP_PENDING"
    FLIPPED_SUPPORT = "FLIPPED_SUPPORT"
    FLIPPED_RESISTANCE = "FLIPPED_RESISTANCE"
    RETIRED = "RETIRED"


class ReactionKind(StrEnum):
    STRONG_REACTION = "STRONG_REACTION"
    VALID_REACTION = "VALID_REACTION"
    WEAK_REACTION = "WEAK_REACTION"
    FAILED_REACTION = "FAILED_REACTION"
    WICK_SWEEP_RECLAIM = "WICK_SWEEP_RECLAIM"


class LiveLevelState(StrEnum):
    NONE = "NONE"
    APPROACHING = "APPROACHING"
    INSIDE_ZONE = "INSIDE_ZONE"
    WICK_PROBE = "WICK_PROBE"
    PENDING_CLOSE_BREAK = "PENDING_CLOSE_BREAK"


class SupportResistanceConfig(ContractModel):
    atr_period: int = Field(default=14, ge=2)
    cluster_distance_atr: Decimal = Field(default=Decimal("0.35"), gt=0)
    confluence_distance_pct: Decimal = Field(default=Decimal("0.0035"), ge=0)
    invalidation_buffer_atr: Decimal = Field(default=Decimal("0.15"), ge=0)
    valid_reaction_atr: Decimal = Field(default=Decimal("0.75"), gt=0)
    strong_reaction_atr: Decimal = Field(default=Decimal("1.50"), gt=0)
    reaction_window_bars: int = Field(default=5, ge=1, le=20)
    weakening_inside_lookback: int = Field(default=10, ge=5, le=50)
    weakening_inside_closes: int = Field(default=3, ge=2, le=10)
    maximum_zones_per_timeframe: int = Field(default=80, ge=10, le=250)
    approach_distance_atr: Decimal = Field(default=Decimal("0.50"), gt=0)

    @model_validator(mode="after")
    def validate_thresholds(self) -> SupportResistanceConfig:
        if self.strong_reaction_atr <= self.valid_reaction_atr:
            raise ValueError("strong reaction threshold must exceed valid threshold")
        if self.weakening_inside_closes > self.weakening_inside_lookback:
            raise ValueError("inside-close threshold cannot exceed its lookback")
        return self


DEFAULT_SUPPORT_RESISTANCE_CONFIG = SupportResistanceConfig()


class LevelSourceEvidence(ContractModel):
    source_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    kind: LevelSourceKind
    swing_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    swing_layer: SwingLayer | None = None
    swing_kind: SwingKind
    price: Decimal = Field(gt=0)
    origin_candle_id: str = Field(min_length=1, max_length=512)
    confirmation_candle_id: str = Field(min_length=1, max_length=512)
    occurred_at: datetime
    confirmed_at: datetime
    origin_index: int = Field(ge=0)
    confirmed_index: int = Field(ge=0)
    atr14: Decimal = Field(gt=0)


class LevelReaction(ContractModel):
    reaction_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    zone_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    role_at_test: LevelRole
    kind: ReactionKind
    entered_at: datetime
    resolved_at: datetime
    entry_candle_id: str = Field(min_length=1, max_length=512)
    resolution_candle_id: str = Field(min_length=1, max_length=512)
    entry_index: int = Field(ge=0)
    resolution_index: int = Field(ge=0)
    favorable_excursion_atr: Decimal = Field(ge=0)
    adverse_penetration_atr: Decimal = Field(ge=0)
    bars_to_departure: int | None = Field(default=None, ge=0)
    volume_ratio: Decimal | None = Field(default=None, ge=0)
    wick_crossed_invalidation: bool = False
    close_crossed_invalidation: bool = False
    decision_eligible: Literal[False] = False


class LevelBreakEvidence(ContractModel):
    break_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    zone_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    prior_role: LevelRole
    potential_new_role: LevelRole
    candle_id: str = Field(min_length=1, max_length=512)
    confirmed_at: datetime
    close: Decimal = Field(gt=0)
    required_close: Decimal = Field(gt=0)
    atr14: Decimal = Field(gt=0)
    decision_eligible: Literal[False] = False


class LiveLevelProbe(ContractModel):
    state: LiveLevelState
    observed_at: datetime
    reference_role: LevelRole
    price: Decimal = Field(gt=0)
    distance_atr: Decimal = Field(ge=0)
    decision_eligible: Literal[False] = False
    message: str = "Developing candle cannot confirm a level break, hold, or role flip."


class LevelZone(ContractModel):
    zone_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    lower: Decimal = Field(gt=0)
    upper: Decimal = Field(gt=0)
    center: Decimal = Field(gt=0)
    origin_role: LevelRole
    current_role: LevelRole
    hierarchy: LevelHierarchy
    lifecycle: LevelLifecycle
    sources: tuple[LevelSourceEvidence, ...]
    reactions: tuple[LevelReaction, ...] = ()
    breaks: tuple[LevelBreakEvidence, ...] = ()
    independent_reactions: int = Field(ge=0)
    strong_reactions: int = Field(ge=0)
    valid_reactions: int = Field(ge=0)
    weak_reactions: int = Field(ge=0)
    failed_reactions: int = Field(ge=0)
    wick_sweep_reclaims: int = Field(ge=0)
    latest_reaction: LevelReaction | None = None
    weakening_evidence: tuple[str, ...] = ()
    confirmed_at: datetime
    last_interaction_at: datetime | None = None
    invalidation_close: Decimal | None = Field(default=None, gt=0)
    breakout_acceptance_close: Decimal | None = Field(default=None, gt=0)
    distance_from_spot_pct: Decimal = Field(ge=0)
    near_round_number: Decimal | None = Field(default=None, gt=0)
    confluence_group_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    confluence_timeframes: tuple[MarketTimeframe, ...] = ()
    live_probe: LiveLevelProbe | None = None
    decision_eligible: Literal[False] = False

    @model_validator(mode="after")
    def validate_zone(self) -> LevelZone:
        if not self.lower <= self.center <= self.upper:
            raise ValueError("zone center must be inside its bounds")
        if not self.sources:
            raise ValueError("zone requires source evidence")
        if self.independent_reactions != len(self.reactions):
            raise ValueError("independent reaction count must match evidence")
        if self.current_role == LevelRole.SUPPORT and self.invalidation_close is None:
            raise ValueError("support requires an invalidation close")
        if self.current_role == LevelRole.RESISTANCE and self.breakout_acceptance_close is None:
            raise ValueError("resistance requires an acceptance close")
        return self


class TimeframeSelectedLevels(ContractModel):
    """Two different answers for a single timeframe: execution proximity and structure."""

    nearest_support: LevelZone | None = None
    nearest_resistance: LevelZone | None = None
    next_major_support: LevelZone | None = None
    next_major_resistance: LevelZone | None = None


class TimeframeLevelMap(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    confirmed_through: datetime | None = None
    zones: tuple[LevelZone, ...] = ()
    selected: TimeframeSelectedLevels = Field(default_factory=TimeframeSelectedLevels)
    reason: str | None = None

    @model_validator(mode="after")
    def validate_map(self) -> TimeframeLevelMap:
        if self.status == DataStatus.READY and self.reason is not None:
            raise ValueError("READY level map cannot have an unavailable reason")
        if self.status != DataStatus.READY and self.reason is None:
            raise ValueError("non-READY level map requires a reason")
        return self


class LevelConfluence(ContractModel):
    confluence_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    role: LevelRole
    lower: Decimal = Field(gt=0)
    upper: Decimal = Field(gt=0)
    member_zone_ids: tuple[str, ...]
    timeframes: tuple[MarketTimeframe, ...]
    hierarchy: LevelHierarchy


class SelectedLevels(ContractModel):
    nearest_support: LevelZone | None = None
    nearest_resistance: LevelZone | None = None
    strongest_support: LevelZone | None = None
    strongest_resistance: LevelZone | None = None
    major_support: LevelZone | None = None
    major_resistance: LevelZone | None = None
    currently_testing: tuple[LevelZone, ...] = ()


class SupportResistanceReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = SUPPORT_RESISTANCE_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    structure_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    spot: Decimal | None = Field(default=None, gt=0)
    spot_timeframe: MarketTimeframe | None = None
    timeframes: tuple[TimeframeLevelMap, ...]
    confluences: tuple[LevelConfluence, ...] = ()
    selected: SelectedLevels
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> SupportResistanceReport:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("level report must contain canonical timeframe order")
        if self.status == SnapshotStatus.UNAVAILABLE:
            if self.spot is not None or self.spot_timeframe is not None:
                raise ValueError("unavailable report cannot claim a spot")
        elif self.spot is None or self.spot_timeframe is None:
            raise ValueError("ready or partial report requires a spot")
        return self


@dataclass(frozen=True)
class _Candidate:
    evidence: LevelSourceEvidence
    seed_lower: float
    seed_upper: float


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _timeframe_rank(timeframe: MarketTimeframe) -> int:
    return TIMEFRAME_ORDER.index(timeframe)


def _atr_series(frame: TimeframeSnapshot, period: int) -> list[float | None]:
    return wilder_average(true_ranges(frame.confirmed_candles), period)


def _source_from_swing(point: SwingPoint) -> LevelSourceEvidence | None:
    if point.atr14 is None or point.atr14 <= 0:
        return None
    kind = LevelSourceKind.EXTERNAL_SWING if point.layer == SwingLayer.EXTERNAL else LevelSourceKind.INTERNAL_SWING
    return LevelSourceEvidence(
        source_id=_stable_id(SUPPORT_RESISTANCE_ENGINE_VERSION, kind, point.swing_id),
        timeframe=point.timeframe,
        kind=kind,
        swing_id=point.swing_id,
        swing_layer=point.layer,
        swing_kind=point.kind,
        price=point.price,
        origin_candle_id=point.origin_candle_id,
        confirmation_candle_id=point.confirmation_candle_id,
        occurred_at=point.occurred_at,
        confirmed_at=point.confirmed_at,
        origin_index=point.origin_index,
        confirmed_index=point.confirmed_index,
        atr14=point.atr14,
    )


def _prior_period_source(frame: TimeframeSnapshot, atrs: list[float | None], kind: SwingKind) -> LevelSourceEvidence | None:
    if frame.timeframe not in {MarketTimeframe.MONTHLY, MarketTimeframe.WEEKLY, MarketTimeframe.DAILY} or len(frame.confirmed_candles) < 2:
        return None
    # The latest confirmed candle is the current completed period. A prior
    # period reference must use the preceding completed period instead.
    candle = frame.confirmed_candles[-2]
    atr = atrs[-2]
    if atr is None or atr <= 0:
        return None
    source_kind = LevelSourceKind.PRIOR_PERIOD_HIGH if kind == SwingKind.HIGH else LevelSourceKind.PRIOR_PERIOD_LOW
    price = candle.high if kind == SwingKind.HIGH else candle.low
    return LevelSourceEvidence(
        source_id=_stable_id(SUPPORT_RESISTANCE_ENGINE_VERSION, source_kind, candle.candle_id),
        timeframe=frame.timeframe,
        kind=source_kind,
        swing_kind=kind,
        price=price,
        origin_candle_id=candle.candle_id,
        confirmation_candle_id=candle.candle_id,
        occurred_at=candle.end_at,
        confirmed_at=candle.end_at,
        origin_index=len(frame.confirmed_candles) - 2,
        confirmed_index=len(frame.confirmed_candles) - 2,
        atr14=rounded(atr),
    )


def _candidates(frame: TimeframeSnapshot, structure: TimeframeMarketStructure, atrs: list[float | None], config: SupportResistanceConfig) -> list[_Candidate]:
    if structure.internal is None or structure.external is None:
        return []
    external_origins = {(point.origin_candle_id, point.kind) for point in structure.external.swings}
    sources = [source for point in structure.external.swings if (source := _source_from_swing(point)) is not None]
    sources.extend(
        source
        for point in structure.internal.swings
        if (point.origin_candle_id, point.kind) not in external_origins
        and (source := _source_from_swing(point)) is not None
    )
    for kind in (SwingKind.HIGH, SwingKind.LOW):
        source = _prior_period_source(frame, atrs, kind)
        if source is not None:
            sources.append(source)
    result: list[_Candidate] = []
    for source in sources:
        origin = frame.confirmed_candles[source.origin_index]
        # Preserve the true wick-to-body reaction area of the pivot candle.
        # A structural level is never widened to a fixed percentage band.
        if source.swing_kind == SwingKind.LOW:
            lower, upper = float(origin.low), min(float(origin.open), float(origin.close))
        else:
            lower, upper = max(float(origin.open), float(origin.close)), float(origin.high)
        result.append(_Candidate(source, lower, upper))
    return result


def _cluster_candidates(candidates: list[_Candidate], config: SupportResistanceConfig) -> list[list[_Candidate]]:
    groups: list[list[_Candidate]] = []
    # Swing highs and lows are opposite structural claims. Never merge them
    # merely because their prices happen to be close together.
    for kind in (SwingKind.LOW, SwingKind.HIGH):
        same_side = sorted((item for item in candidates if item.evidence.swing_kind == kind), key=lambda item: float(item.evidence.price))
        for candidate in same_side:
            if not groups or groups[-1][0].evidence.swing_kind != kind:
                groups.append([candidate])
                continue
            combined = [*groups[-1], candidate]
            prices = [float(item.evidence.price) for item in combined]
            atrs = [float(item.evidence.atr14) for item in combined]
            if max(prices) - min(prices) <= median(atrs) * float(config.cluster_distance_atr):
                groups[-1].append(candidate)
            else:
                groups.append([candidate])
    return groups


def _zone_bounds(group: list[_Candidate], config: SupportResistanceConfig) -> tuple[float, float, float]:
    lower, upper = min(item.seed_lower for item in group), max(item.seed_upper for item in group)
    center = median([float(item.evidence.price) for item in group])
    return max(lower, center * 0.0001), upper, center


def _origin_role(sources: list[LevelSourceEvidence]) -> LevelRole:
    structural = [source for source in sources if source.kind in {LevelSourceKind.EXTERNAL_SWING, LevelSourceKind.INTERNAL_SWING}]
    chosen = min(structural or sources, key=lambda source: source.confirmed_at)
    return LevelRole.SUPPORT if chosen.swing_kind == SwingKind.LOW else LevelRole.RESISTANCE


def _hierarchy(sources: list[LevelSourceEvidence]) -> LevelHierarchy:
    if any(source.kind == LevelSourceKind.EXTERNAL_SWING and source.timeframe in {MarketTimeframe.MONTHLY, MarketTimeframe.WEEKLY, MarketTimeframe.DAILY} for source in sources):
        return LevelHierarchy.HTF_MAJOR
    if any(source.kind == LevelSourceKind.EXTERNAL_SWING for source in sources):
        return LevelHierarchy.TIMEFRAME_MAJOR
    return LevelHierarchy.TACTICAL


def _volume_ratio(candles: tuple[CanonicalCandle, ...], index: int) -> Decimal | None:
    if candles[index].volume is None:
        return None
    history = [candle.volume for candle in candles[max(0, index - 20):index] if candle.volume is not None]
    if len(history) < 5 or sum(history) <= 0:
        return None
    return rounded(candles[index].volume / (sum(history) / len(history)))


def _reactions(
    zone_id: str,
    frame: TimeframeSnapshot,
    lower: float,
    upper: float,
    origin_role: LevelRole,
    confirmed_index: int,
    atrs: list[float | None],
    config: SupportResistanceConfig,
) -> list[LevelReaction]:
    candles, result = frame.confirmed_candles, []
    index = confirmed_index + 1
    breaks = _breaks(zone_id, frame, lower, upper, origin_role, confirmed_index, atrs, config)
    while index < len(candles):
        prior_breaks = [event for event in breaks if event.confirmed_at < candles[index].end_at]
        last_side = prior_breaks[-1].potential_new_role if prior_breaks else origin_role
        entry = candles[index]
        if float(entry.high) < lower or float(entry.low) > upper:
            index += 1
            continue
        atr = atrs[index]
        if atr is None or atr <= 0:
            index += 1
            continue
        role, buffer = last_side, atr * float(config.invalidation_buffer_atr)
        window_end = min(len(candles) - 1, index + config.reaction_window_bars)
        failed = wick = False
        failure_index = departure_index = None
        favorable = adverse = 0.0
        for outcome_index in range(index, window_end + 1):
            candle = candles[outcome_index]
            if role == LevelRole.SUPPORT:
                favorable = max(favorable, (float(candle.high) - upper) / atr)
                adverse = max(adverse, (lower - float(candle.low)) / atr)
                boundary = lower - buffer
                if float(candle.close) < boundary:
                    failed, failure_index = True, outcome_index
                    break
                wick = wick or (float(candle.low) < boundary and float(candle.close) >= boundary)
                if departure_index is None and float(candle.close) >= upper + atr * float(config.valid_reaction_atr):
                    departure_index = outcome_index
            else:
                favorable = max(favorable, (lower - float(candle.low)) / atr)
                adverse = max(adverse, (float(candle.high) - upper) / atr)
                boundary = upper + buffer
                if float(candle.close) > boundary:
                    failed, failure_index = True, outcome_index
                    break
                wick = wick or (float(candle.high) > boundary and float(candle.close) <= boundary)
                if departure_index is None and float(candle.close) <= lower - atr * float(config.valid_reaction_atr):
                    departure_index = outcome_index
        # Strength/wick classification observes the whole reaction window.
        # Do not date it at an earlier departure, or publish a partial window
        # that can change when later confirmed candles arrive.
        if failure_index is None and index + config.reaction_window_bars >= len(candles):
            break
        resolution = failure_index if failure_index is not None else window_end
        if failed:
            kind = ReactionKind.FAILED_REACTION
        elif wick:
            kind = ReactionKind.WICK_SWEEP_RECLAIM
        elif favorable >= float(config.strong_reaction_atr):
            kind = ReactionKind.STRONG_REACTION
        elif favorable >= float(config.valid_reaction_atr):
            kind = ReactionKind.VALID_REACTION
        else:
            kind = ReactionKind.WEAK_REACTION
        result.append(
            LevelReaction(
                reaction_id=_stable_id(SUPPORT_RESISTANCE_ENGINE_VERSION, zone_id, entry.candle_id, role),
                zone_id=zone_id,
                timeframe=frame.timeframe,
                role_at_test=role,
                kind=kind,
                entered_at=entry.end_at,
                resolved_at=candles[resolution].end_at,
                entry_candle_id=entry.candle_id,
                resolution_candle_id=candles[resolution].candle_id,
                entry_index=index,
                resolution_index=resolution,
                favorable_excursion_atr=rounded(max(favorable, 0.0)),
                adverse_penetration_atr=rounded(max(adverse, 0.0)),
                bars_to_departure=departure_index - index if departure_index is not None else None,
                volume_ratio=_volume_ratio(candles, index),
                wick_crossed_invalidation=wick,
                close_crossed_invalidation=failed,
            )
        )
        if failed:
            # A confirmed break can be followed immediately by an opposite-
            # side retest. Do not skip that retest while seeking another exit.
            index = resolution + 1
            continue
        scan = resolution + 1
        while scan < len(candles):
            close = float(candles[scan].close)
            reset = atr * float(config.valid_reaction_atr)
            if close >= upper + reset or close <= lower - reset:
                break
            scan += 1
        index = scan
    return result


def _breaks(
    zone_id: str,
    frame: TimeframeSnapshot,
    lower: float,
    upper: float,
    origin_role: LevelRole,
    confirmed_index: int,
    atrs: list[float | None],
    config: SupportResistanceConfig,
) -> list[LevelBreakEvidence]:
    result, role = [], origin_role
    for index in range(confirmed_index + 1, len(frame.confirmed_candles)):
        atr = atrs[index]
        if atr is None or atr <= 0:
            continue
        candle = frame.confirmed_candles[index]
        if role == LevelRole.SUPPORT:
            boundary, new_role = lower - atr * float(config.invalidation_buffer_atr), LevelRole.RESISTANCE
            crossed = float(candle.close) < boundary
        else:
            boundary, new_role = upper + atr * float(config.invalidation_buffer_atr), LevelRole.SUPPORT
            crossed = float(candle.close) > boundary
        if not crossed:
            continue
        result.append(
            LevelBreakEvidence(
                break_id=_stable_id(SUPPORT_RESISTANCE_ENGINE_VERSION, zone_id, role, candle.candle_id),
                zone_id=zone_id,
                timeframe=frame.timeframe,
                prior_role=role,
                potential_new_role=new_role,
                candle_id=candle.candle_id,
                confirmed_at=candle.end_at,
                close=candle.close,
                required_close=rounded(boundary),
                atr14=rounded(atr),
            )
        )
        role = new_role
    return result


def _weakening(reactions: list[LevelReaction], frame: TimeframeSnapshot, lower: float, upper: float, config: SupportResistanceConfig, confirmed_index: int = 0) -> tuple[str, ...]:
    flags: list[str] = []
    if len(reactions) >= 3:
        moves = [float(item.favorable_excursion_atr) for item in reactions[-3:]]
        if moves[0] > moves[1] > moves[2]:
            flags.append("reaction_magnitude_contracting")
    if len(reactions) >= 4:
        recent = reactions[-4:]
        gaps = [b.entry_index - a.entry_index for a, b in zip(recent, recent[1:])]
        if gaps[0] > gaps[1] > gaps[2]:
            flags.append("test_intervals_compressing")
    inside = sum(lower <= float(c.close) <= upper for c in frame.confirmed_candles[max(confirmed_index + 1, len(frame.confirmed_candles) - config.weakening_inside_lookback):])
    if inside >= config.weakening_inside_closes:
        flags.append("repeated_recent_closes_inside_zone")
    if len(reactions) >= 2 and all(item.kind == ReactionKind.WEAK_REACTION for item in reactions[-2:]):
        flags.append("two_latest_reactions_weak")
    return tuple(flags)


def _round_increment(price: float) -> float:
    if price < 20:
        return 1.0
    if price < 100:
        return 5.0
    if price < 500:
        return 10.0
    if price < 1000:
        return 25.0
    if price < 5000:
        return 50.0
    return 100.0


def _near_round_number(center: float, atr: float) -> Decimal | None:
    increment = _round_increment(center)
    candidate = round(center / increment) * increment
    return rounded(candidate) if candidate > 0 and abs(center - candidate) <= atr * 0.10 else None


def _live_probe(frame: TimeframeSnapshot, role: LevelRole, lower: float, upper: float, atr: float, config: SupportResistanceConfig) -> LiveLevelProbe | None:
    candle = frame.developing_candle
    if candle is None or atr <= 0:
        return None
    price, buffer = float(candle.close), atr * float(config.invalidation_buffer_atr)
    if role == LevelRole.SUPPORT:
        boundary = lower - buffer
        if price < boundary:
            state = LiveLevelState.PENDING_CLOSE_BREAK
        elif float(candle.low) < boundary:
            state = LiveLevelState.WICK_PROBE
        elif float(candle.high) >= lower and float(candle.low) <= upper:
            state = LiveLevelState.INSIDE_ZONE
        else:
            state = LiveLevelState.APPROACHING if max(0.0, price - upper) <= atr * float(config.approach_distance_atr) else LiveLevelState.NONE
    else:
        boundary = upper + buffer
        if price > boundary:
            state = LiveLevelState.PENDING_CLOSE_BREAK
        elif float(candle.high) > boundary:
            state = LiveLevelState.WICK_PROBE
        elif float(candle.high) >= lower and float(candle.low) <= upper:
            state = LiveLevelState.INSIDE_ZONE
        else:
            state = LiveLevelState.APPROACHING if max(0.0, lower - price) <= atr * float(config.approach_distance_atr) else LiveLevelState.NONE
    distance = 0.0 if lower <= price <= upper else min(abs(price - lower), abs(price - upper)) / atr
    return LiveLevelProbe(state=state, observed_at=candle.observed_at, reference_role=role, price=candle.close, distance_atr=rounded(distance))


def _lifecycle(origin: LevelRole, current: LevelRole, reactions: list[LevelReaction], breaks: list[LevelBreakEvidence], weakening: tuple[str, ...], inside: bool, final_at: datetime, probe: LiveLevelProbe | None) -> LevelLifecycle:
    # Confirmed breaks survive a return inside the zone and live probes.
    # Every flip, including a flip back to the original role, needs a retest.
    if len(breaks) >= 3:
        return LevelLifecycle.RETIRED
    if breaks:
        event = breaks[-1]
        held = any(r.role_at_test == current and r.entered_at > event.confirmed_at
                   and r.resolved_at <= final_at
                   and r.kind in {ReactionKind.STRONG_REACTION, ReactionKind.VALID_REACTION, ReactionKind.WICK_SWEEP_RECLAIM}
                   for r in reactions)
        if not held:
            return LevelLifecycle.BROKEN if event.confirmed_at == final_at else LevelLifecycle.ROLE_FLIP_PENDING
        return LevelLifecycle.FLIPPED_SUPPORT if current == LevelRole.SUPPORT else LevelLifecycle.FLIPPED_RESISTANCE
    if probe is not None and probe.state == LiveLevelState.PENDING_CLOSE_BREAK:
        return LevelLifecycle.BREAK_PENDING
    if inside:
        return LevelLifecycle.TESTING
    if weakening:
        return LevelLifecycle.WEAKENING
    held_count = sum(r.role_at_test == current and r.kind in {ReactionKind.STRONG_REACTION, ReactionKind.VALID_REACTION, ReactionKind.WICK_SWEEP_RECLAIM} for r in reactions)
    if held_count >= 2:
        return LevelLifecycle.ESTABLISHED
    if held_count == 1:
        return LevelLifecycle.HELD
    return LevelLifecycle.FRESH


def _build_zone(group: list[_Candidate], frame: TimeframeSnapshot, atrs: list[float | None], spot: Decimal, config: SupportResistanceConfig) -> LevelZone:
    sources = sorted((item.evidence for item in group), key=lambda item: (item.confirmed_at, item.source_id))
    lower, upper, center = _zone_bounds(group, config)
    origin = _origin_role(sources)
    confirmed_index = max(source.confirmed_index for source in sources)
    zone_id = _stable_id(SUPPORT_RESISTANCE_ENGINE_VERSION, frame.timeframe, *(source.source_id for source in sources))
    reactions = _reactions(zone_id, frame, lower, upper, origin, confirmed_index, atrs, config)
    breaks = _breaks(zone_id, frame, lower, upper, origin, confirmed_index, atrs, config)
    current = breaks[-1].potential_new_role if breaks else origin
    weakening = _weakening(reactions, frame, lower, upper, config, confirmed_index)
    final_atr = atrs[-1] or median(float(source.atr14) for source in sources)
    probe = _live_probe(frame, current, lower, upper, final_atr, config)
    lifecycle = _lifecycle(
        origin,
        current,
        reactions,
        breaks,
        weakening,
        lower <= float(frame.confirmed_candles[-1].close) <= upper,
        frame.confirmed_candles[-1].end_at,
        probe,
    )
    counts = {kind: sum(reaction.kind == kind for reaction in reactions) for kind in ReactionKind}
    buffer = final_atr * float(config.invalidation_buffer_atr)
    spot_value = float(spot)
    distance = 0.0 if lower <= spot_value <= upper else min(abs(spot_value - lower), abs(spot_value - upper)) / spot_value * 100
    return LevelZone(
        zone_id=zone_id,
        timeframe=frame.timeframe,
        lower=rounded(lower),
        upper=rounded(upper),
        center=rounded(center),
        origin_role=origin,
        current_role=current,
        hierarchy=_hierarchy(sources),
        lifecycle=lifecycle,
        sources=tuple(sources),
        reactions=tuple(reactions),
        breaks=tuple(breaks),
        independent_reactions=len(reactions),
        strong_reactions=counts[ReactionKind.STRONG_REACTION],
        valid_reactions=counts[ReactionKind.VALID_REACTION],
        weak_reactions=counts[ReactionKind.WEAK_REACTION],
        failed_reactions=counts[ReactionKind.FAILED_REACTION],
        wick_sweep_reclaims=counts[ReactionKind.WICK_SWEEP_RECLAIM],
        latest_reaction=reactions[-1] if reactions else None,
        weakening_evidence=weakening,
        confirmed_at=max(source.confirmed_at for source in sources),
        last_interaction_at=reactions[-1].entered_at if reactions else None,
        invalidation_close=rounded(lower - buffer) if current == LevelRole.SUPPORT else None,
        breakout_acceptance_close=rounded(upper + buffer) if current == LevelRole.RESISTANCE else None,
        distance_from_spot_pct=rounded(distance),
        near_round_number=_near_round_number(center, final_atr),
        live_probe=probe,
    )


def _timeframe_map(frame: TimeframeSnapshot, structure: TimeframeMarketStructure, spot: Decimal, config: SupportResistanceConfig) -> TimeframeLevelMap:
    if frame.status != DataStatus.READY or structure.status != DataStatus.READY:
        status = frame.status if frame.status != DataStatus.READY else structure.status
        return TimeframeLevelMap(
            timeframe=frame.timeframe,
            status=status,
            confirmed_through=frame.confirmed_through,
            reason=frame.reason or structure.reason or "structure unavailable",
        )
    atrs = _atr_series(frame, config.atr_period)
    zones = [
        _build_zone(group, frame, atrs, spot, config)
        for group in _cluster_candidates(_candidates(frame, structure, atrs, config), config)
    ]
    zones = sorted(zones, key=lambda zone: (zone.center, zone.zone_id))[-config.maximum_zones_per_timeframe:]
    return TimeframeLevelMap(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        confirmed_through=frame.confirmed_through,
        zones=tuple(zones),
    )


def _zones_confluent(first: LevelZone, second: LevelZone, config: SupportResistanceConfig) -> bool:
    if first.current_role != second.current_role:
        return False
    if max(first.lower, second.lower) <= min(first.upper, second.upper):
        return True
    center = (float(first.center) + float(second.center)) / 2
    return abs(float(first.center) - float(second.center)) <= center * float(config.confluence_distance_pct)


def _confluences(zones: list[LevelZone], config: SupportResistanceConfig) -> tuple[list[LevelConfluence], dict[str, LevelConfluence]]:
    result: list[LevelConfluence] = []
    membership: dict[str, LevelConfluence] = {}
    for role in LevelRole:
        groups: list[list[LevelZone]] = []
        for zone in sorted((item for item in zones if item.current_role == role), key=lambda item: item.center):
            group = next((items for items in groups if all(_zones_confluent(zone, member, config) for member in items)), None)
            if group is None:
                groups.append([zone])
            else:
                group.append(zone)
        for group in groups:
            timeframes = tuple(tf for tf in TIMEFRAME_ORDER if any(zone.timeframe == tf for zone in group))
            if len(timeframes) < 2:
                continue
            lower, upper = max(zone.lower for zone in group), min(zone.upper for zone in group)
            if lower > upper:
                lower, upper = min(zone.lower for zone in group), max(zone.upper for zone in group)
            member_ids = tuple(sorted(zone.zone_id for zone in group))
            hierarchy = min((zone.hierarchy for zone in group), key=lambda value: list(LevelHierarchy).index(value))
            item = LevelConfluence(
                confluence_id=_stable_id(SUPPORT_RESISTANCE_ENGINE_VERSION, "CONFLUENCE", role, *member_ids),
                role=role,
                lower=lower,
                upper=upper,
                member_zone_ids=member_ids,
                timeframes=timeframes,
                hierarchy=hierarchy,
            )
            result.append(item)
            membership.update({zone.zone_id: item for zone in group})
    return result, membership


def _attach_confluence(maps: list[TimeframeLevelMap], membership: dict[str, LevelConfluence]) -> list[TimeframeLevelMap]:
    return [
        item.model_copy(
            update={
                "zones": tuple(
                    zone.model_copy(update={"confluence_group_id": membership[zone.zone_id].confluence_id, "confluence_timeframes": membership[zone.zone_id].timeframes})
                    if zone.zone_id in membership
                    else zone
                    for zone in item.zones
                )
            }
        )
        for item in maps
    ]


def _active(zone: LevelZone) -> bool:
    return zone.lifecycle not in {LevelLifecycle.BROKEN, LevelLifecycle.ROLE_FLIP_PENDING, LevelLifecycle.RETIRED}


def _timeframe_selected(zones: tuple[LevelZone, ...]) -> TimeframeSelectedLevels:
    """Keep a close execution reference separate from the next structural one.

    A close support/resistance is useful when price is testing it; it should
    not overwrite the next confirmed major swing just because it is closer to
    spot.  When a timeframe has only one active major zone, both references
    may intentionally point to that same audited zone.
    """
    def select(role: LevelRole) -> tuple[LevelZone | None, LevelZone | None]:
        active = [zone for zone in zones if zone.current_role == role and _active(zone)]
        nearest = min(active, key=lambda zone: zone.distance_from_spot_pct, default=None)
        major = [zone for zone in active if zone.hierarchy != LevelHierarchy.TACTICAL]
        distinct_major = [zone for zone in major if nearest is None or zone.zone_id != nearest.zone_id]
        next_major = min(distinct_major or major, key=lambda zone: zone.distance_from_spot_pct, default=None)
        return nearest, next_major

    nearest_support, next_major_support = select(LevelRole.SUPPORT)
    nearest_resistance, next_major_resistance = select(LevelRole.RESISTANCE)
    return TimeframeSelectedLevels(
        nearest_support=nearest_support,
        nearest_resistance=nearest_resistance,
        next_major_support=next_major_support,
        next_major_resistance=next_major_resistance,
    )


def _attach_timeframe_selection(maps: list[TimeframeLevelMap]) -> list[TimeframeLevelMap]:
    return [item.model_copy(update={"selected": _timeframe_selected(item.zones)}) for item in maps]


def _structural_rank(zone: LevelZone) -> tuple[int, int, int, int, int, Decimal]:
    lifecycle_order = {
        LevelLifecycle.ESTABLISHED: 0,
        LevelLifecycle.FLIPPED_SUPPORT: 1,
        LevelLifecycle.FLIPPED_RESISTANCE: 1,
        LevelLifecycle.HELD: 2,
        LevelLifecycle.TESTING: 3,
        LevelLifecycle.FRESH: 4,
        LevelLifecycle.BREAK_PENDING: 5,
        LevelLifecycle.WEAKENING: 6,
    }
    valid = zone.strong_reactions + zone.valid_reactions + zone.wick_sweep_reclaims
    return (
        list(LevelHierarchy).index(zone.hierarchy),
        -len(zone.confluence_timeframes),
        lifecycle_order.get(zone.lifecycle, 9),
        -valid,
        _timeframe_rank(zone.timeframe),
        zone.distance_from_spot_pct,
    )


def _selected(zones: list[LevelZone]) -> SelectedLevels:
    supports = [zone for zone in zones if zone.current_role == LevelRole.SUPPORT and _active(zone)]
    resistances = [zone for zone in zones if zone.current_role == LevelRole.RESISTANCE and _active(zone)]
    major_supports = [zone for zone in supports if zone.hierarchy == LevelHierarchy.HTF_MAJOR]
    major_resistances = [zone for zone in resistances if zone.hierarchy == LevelHierarchy.HTF_MAJOR]
    return SelectedLevels(
        nearest_support=min(supports, key=lambda zone: zone.distance_from_spot_pct, default=None),
        nearest_resistance=min(resistances, key=lambda zone: zone.distance_from_spot_pct, default=None),
        strongest_support=min(supports, key=_structural_rank, default=None),
        strongest_resistance=min(resistances, key=_structural_rank, default=None),
        major_support=min(major_supports, key=lambda zone: zone.distance_from_spot_pct, default=None),
        major_resistance=min(major_resistances, key=lambda zone: zone.distance_from_spot_pct, default=None),
        currently_testing=tuple(sorted((zone for zone in zones if zone.lifecycle == LevelLifecycle.TESTING), key=lambda zone: (_timeframe_rank(zone.timeframe), zone.center))),
    )


def _spot(snapshot: CanonicalMarketSnapshot) -> tuple[Decimal | None, MarketTimeframe | None]:
    for frame in reversed(snapshot.timeframes):
        if frame.status == DataStatus.READY and frame.confirmed_candles:
            return frame.confirmed_candles[-1].close, frame.timeframe
    return None, None


def analyze_support_resistance(
    snapshot: CanonicalMarketSnapshot,
    config: SupportResistanceConfig = DEFAULT_SUPPORT_RESISTANCE_CONFIG,
    structure: MarketStructureReport | None = None,
) -> SupportResistanceReport:
    structure = structure or analyze_market_structure(snapshot)
    if structure.snapshot_id != snapshot.snapshot_id:
        raise ValueError("structure report must belong to the supplied snapshot")
    spot, spot_timeframe = _spot(snapshot)
    structures = {item.timeframe: item for item in structure.timeframes}
    if spot is None:
        maps = [
            TimeframeLevelMap(
                timeframe=frame.timeframe,
                status=frame.status,
                confirmed_through=frame.confirmed_through,
                reason=frame.reason or "no ready timeframe",
            )
            for frame in snapshot.timeframes
        ]
    else:
        maps = [_timeframe_map(frame, structures[frame.timeframe], spot, config) for frame in snapshot.timeframes]
    confluences, membership = _confluences([zone for item in maps for zone in item.zones], config)
    maps = _attach_confluence(maps, membership)
    maps = _attach_timeframe_selection(maps)
    zones = [zone for item in maps for zone in item.zones]
    ready_count = sum(item.status == DataStatus.READY for item in maps)
    status = (
        SnapshotStatus.COMPLETE
        if ready_count == len(TIMEFRAME_ORDER)
        else SnapshotStatus.PARTIAL
        if ready_count or spot is not None
        else SnapshotStatus.UNAVAILABLE
    )
    flags = []
    if status != SnapshotStatus.COMPLETE:
        flags.append(f"timeframe_coverage:{ready_count}/{len(TIMEFRAME_ORDER)}")
    if not zones:
        flags.append("no_confirmed_level_candidates")
    return SupportResistanceReport(
        report_id=_stable_id(SUPPORT_RESISTANCE_ENGINE_VERSION, snapshot.snapshot_id, structure.report_id),
        snapshot_id=snapshot.snapshot_id,
        structure_report_id=structure.report_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        spot=spot,
        spot_timeframe=spot_timeframe,
        timeframes=tuple(maps),
        confluences=tuple(sorted(confluences, key=lambda item: (list(LevelRole).index(item.role), item.lower, item.confluence_id))),
        selected=_selected(zones),
        quality_flags=tuple(flags),
    )
