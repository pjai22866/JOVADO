"""Deterministic multi-strategy router for Daily, 1H, and 15m lanes.

The registry consumes frozen Research v2 evidence.  Every family remains an
independent, hard-gated candidate; no confidence score or weighted blend is
used.  The router selects a preferred ready candidate lexicographically by
state, user-approved horizon preference, and family priority.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.candle_confirmation import CandleConfirmationReport
from app.domains.research_v2.candle_formations import (
    CandleFormationReport,
    CandlePattern,
    PatternDirection,
    PatternFamily,
)
from app.domains.research_v2.contracts import (
    CanonicalCandle,
    CanonicalMarketSnapshot,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    SnapshotStatus,
)
from app.domains.research_v2.liquidity import (
    LiquidityReport,
    PoolKind,
    PoolLifecycle,
    SweepDirection,
    SweepEvent,
)
from app.domains.research_v2.market_structure import (
    MarketStructureReport,
    StructureBreakEvent,
    StructureBreakKind,
    StructureDirection,
    StructureState,
)
from app.domains.research_v2.personal_setup_profile import (
    DEFAULT_PERSONAL_SETUP_PROFILE,
    PersonalTargetPolicy,
    PersonalSetupProfile,
)
from app.domains.research_v2.rsi_momentum import RsiDirection, RsiMomentumReport
from app.domains.research_v2.setup_htf_sweep_pullback import (
    SetupGateDisposition,
    TradeSetupState,
)
from app.domains.research_v2.support_resistance import (
    LevelLifecycle,
    LevelRole,
    LevelZone,
    SupportResistanceReport,
)
from app.domains.research_v2.trend import (
    TrendHealthState,
    TrendReport,
    TrendState,
)
from app.domains.research_v2.velocity import VelocityReport
from app.domains.research_v2.versions import MULTI_STRATEGY_REGISTRY_VERSION
from app.domains.research_v2.volatility_risk import VolatilityRiskReport


class StrategyFamily(StrEnum):
    LIQUIDITY_SWEEP_PULLBACK = "LIQUIDITY_SWEEP_PULLBACK"
    EMA_TREND_PULLBACK = "EMA_TREND_PULLBACK"
    BREAKOUT_RETEST = "BREAKOUT_RETEST"
    RANGE_ROTATION = "RANGE_ROTATION"
    HTF_REVERSAL = "HTF_REVERSAL"
    COMPRESSION_RELEASE = "COMPRESSION_RELEASE"
    OPENING_RANGE_RETEST = "OPENING_RANGE_RETEST"
    VWAP_RECLAIM = "VWAP_RECLAIM"
    PRIOR_PERIOD_LIQUIDITY = "PRIOR_PERIOD_LIQUIDITY"


FAMILY_ORDER: tuple[StrategyFamily, ...] = tuple(StrategyFamily)


class StrategyDirection(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"
    NEUTRAL = "NEUTRAL"


class StrategyRegime(StrEnum):
    TRENDING_BULLISH = "TRENDING_BULLISH"
    TRENDING_BEARISH = "TRENDING_BEARISH"
    RANGE = "RANGE"
    TRANSITION = "TRANSITION"
    UNAVAILABLE = "UNAVAILABLE"


class StrategyHorizon(StrEnum):
    SWING = "SWING"
    SHORT_SWING = "SHORT_SWING"
    INTRADAY = "INTRADAY"


LANE_ORDER: tuple[MarketTimeframe, ...] = (
    MarketTimeframe.DAILY,
    MarketTimeframe.HOURLY,
    MarketTimeframe.FIFTEEN_MINUTES,
)


class StrategyRegistryConfig(ContractModel):
    location_tolerance_atr: Decimal = Field(default=Decimal("0.35"), ge=0, le=2)
    ema_touch_tolerance_atr: Decimal = Field(default=Decimal("0.20"), ge=0, le=1)
    retest_tolerance_atr: Decimal = Field(default=Decimal("0.15"), ge=0, le=1)
    stop_buffer_atr: Decimal = Field(default=Decimal("0.25"), ge=0, le=2)
    minimum_reward_to_risk: Decimal = Field(default=Decimal("2.00"), gt=0, le=10)
    recent_event_bars: int = Field(default=6, ge=1, le=20)
    opening_range_bars: int = Field(default=2, ge=1, le=4)
    target_policy: PersonalTargetPolicy = PersonalTargetPolicy.NEAREST_VALID_THEN_MAJOR
    require_volume_confirmation_for_breakout: bool = True


DEFAULT_STRATEGY_REGISTRY_CONFIG = StrategyRegistryConfig()


class StrategyGate(ContractModel):
    name: str = Field(min_length=1, max_length=64)
    disposition: SetupGateDisposition
    headline: str = Field(min_length=1, max_length=256)
    evidence: tuple[str, ...] = ()


class StrategyPricePlan(ContractModel):
    entry_price: Decimal | None = Field(default=None, gt=0)
    structural_invalidation_price: Decimal | None = Field(default=None, gt=0)
    buffered_stop_price: Decimal | None = Field(default=None, gt=0)
    target_price: Decimal | None = Field(default=None, gt=0)
    risk_per_share: Decimal | None = Field(default=None, gt=0)
    reward_to_risk: Decimal | None = Field(default=None, gt=0)
    target_basis: str | None = Field(default=None, max_length=256)


class StrategyCandidate(ContractModel):
    candidate_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    family: StrategyFamily
    setup_timeframe: MarketTimeframe
    context_timeframes: tuple[MarketTimeframe, ...]
    confirmation_timeframe: MarketTimeframe
    horizon: StrategyHorizon
    regime: StrategyRegime
    direction: StrategyDirection
    state: TradeSetupState
    headline: str = Field(min_length=1, max_length=256)
    reason: str = Field(min_length=1, max_length=1024)
    gates: tuple[StrategyGate, ...]
    plan: StrategyPricePlan = Field(default_factory=StrategyPricePlan)
    blockers: tuple[str, ...] = ()
    pending_confirmations: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    confirmed_through: datetime | None = None
    entry_ready: bool = False
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_candidate(self) -> StrategyCandidate:
        if self.entry_ready != (self.state == TradeSetupState.ENTRY_READY):
            raise ValueError("entry_ready must match ENTRY_READY state")
        released = (
            self.plan.entry_price,
            self.plan.structural_invalidation_price,
            self.plan.buffered_stop_price,
            self.plan.target_price,
            self.plan.risk_per_share,
            self.plan.reward_to_risk,
        )
        if self.entry_ready and any(item is None for item in released):
            raise ValueError("ENTRY_READY strategy candidate requires complete price geometry")
        if self.entry_ready:
            entry, invalidation, stop, target, risk, rr = released
            assert all(value is not None for value in released)
            if self.direction == StrategyDirection.LONG:
                valid = stop <= invalidation < entry < target
            elif self.direction == StrategyDirection.SHORT:
                valid = target < entry < invalidation <= stop
            else:
                valid = False
            if not valid:
                raise ValueError("ENTRY_READY requires directional stop/invalidation/entry/target geometry")
            expected_risk = abs(entry - stop)
            if abs(risk - expected_risk) > Decimal("0.0002"):
                raise ValueError("risk_per_share must match entry and buffered stop")
            if abs(rr - abs(target - entry) / expected_risk) > Decimal("0.011"):
                raise ValueError("reward_to_risk must match released prices")
        if not self.entry_ready and any(item is not None for item in released):
            raise ValueError("non-ready strategy candidate cannot release price geometry")
        return self


class TimeframeStrategyLane(ContractModel):
    timeframe: MarketTimeframe
    horizon: StrategyHorizon
    regime: StrategyRegime
    status: DataStatus
    candidates: tuple[StrategyCandidate, ...]
    preferred_candidate_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    focus_candidate_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    ready_count: int = Field(ge=0)
    conflict: bool = False
    summary: str = Field(min_length=1, max_length=512)

    @model_validator(mode="after")
    def validate_lane(self) -> TimeframeStrategyLane:
        if tuple(item.family for item in self.candidates) != FAMILY_ORDER:
            raise ValueError("lane candidates must use canonical family order")
        identifiers = {item.candidate_id for item in self.candidates}
        if self.preferred_candidate_id is not None and self.preferred_candidate_id not in identifiers:
            raise ValueError("preferred candidate must belong to its lane")
        if self.focus_candidate_id is not None and self.focus_candidate_id not in identifiers:
            raise ValueError("focus candidate must belong to its lane")
        if self.ready_count != sum(item.entry_ready for item in self.candidates):
            raise ValueError("ready_count must match lane candidates")
        return self


class MultiStrategySetupReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = MULTI_STRATEGY_REGISTRY_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    lanes: tuple[TimeframeStrategyLane, ...]
    overall_preferred_candidate_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    total_ready: int = Field(ge=0)
    dependency_report_ids: tuple[str, ...]
    summary: str = Field(min_length=1, max_length=512)
    methodology: tuple[str, ...] = (
        "Daily uses Monthly/Weekly context; 1H uses Weekly/Daily context; 15m uses Daily/1H context.",
        "Every family is evaluated independently with hard gates and confirmed candles only.",
        "No weighted score or confidence blend is used.",
        "A lane with simultaneous long and short ready candidates is marked conflicted and has no preferred trade.",
        "Daily is preferred over 1H, and 1H over 15m, only after entry readiness and directional consistency are established.",
    )
    trade_authorization: Literal[False] = False
    personal_profile: PersonalSetupProfile = Field(default_factory=lambda: DEFAULT_PERSONAL_SETUP_PROFILE)

    @model_validator(mode="after")
    def validate_report(self) -> MultiStrategySetupReport:
        if tuple(item.timeframe for item in self.lanes) != LANE_ORDER:
            raise ValueError("strategy lanes must be D, 1H, and 15m")
        candidates = {item.candidate_id for lane in self.lanes for item in lane.candidates}
        if self.overall_preferred_candidate_id is not None and self.overall_preferred_candidate_id not in candidates:
            raise ValueError("overall preferred candidate must belong to a lane")
        if self.total_ready != sum(lane.ready_count for lane in self.lanes):
            raise ValueError("total_ready must match all lanes")
        return self


def _q(value: Decimal | float, places: str = "0.0001") -> Decimal:
    return Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode()).hexdigest()


def _item(report: object, timeframe: MarketTimeframe):
    return next(item for item in getattr(report, "timeframes") if item.timeframe == timeframe)


def _context_timeframes(timeframe: MarketTimeframe) -> tuple[MarketTimeframe, ...]:
    return {
        MarketTimeframe.DAILY: (MarketTimeframe.MONTHLY, MarketTimeframe.WEEKLY),
        MarketTimeframe.HOURLY: (MarketTimeframe.WEEKLY, MarketTimeframe.DAILY),
        MarketTimeframe.FIFTEEN_MINUTES: (MarketTimeframe.DAILY, MarketTimeframe.HOURLY),
    }[timeframe]


def _horizon(timeframe: MarketTimeframe) -> StrategyHorizon:
    return {
        MarketTimeframe.DAILY: StrategyHorizon.SWING,
        MarketTimeframe.HOURLY: StrategyHorizon.SHORT_SWING,
        MarketTimeframe.FIFTEEN_MINUTES: StrategyHorizon.INTRADAY,
    }[timeframe]


def _regime(trend_item: object, structure_item: object) -> StrategyRegime:
    if getattr(trend_item, "status", None) != DataStatus.READY:
        return StrategyRegime.UNAVAILABLE
    state = getattr(trend_item, "state", TrendState.INSUFFICIENT_DATA)
    internal = getattr(structure_item, "internal", None)
    external = getattr(structure_item, "external", None)
    structure_states = {
        getattr(internal, "state", StructureState.INSUFFICIENT_DATA),
        getattr(external, "state", StructureState.INSUFFICIENT_DATA),
    }
    if state in {TrendState.BULLISH, TrendState.PROVISIONAL_BULLISH}:
        return StrategyRegime.TRENDING_BULLISH
    if state in {TrendState.BEARISH, TrendState.PROVISIONAL_BEARISH}:
        return StrategyRegime.TRENDING_BEARISH
    if state == TrendState.SIDEWAYS or StructureState.RANGE in structure_states:
        return StrategyRegime.RANGE
    return StrategyRegime.TRANSITION


def _context_direction(trend: TrendReport, timeframe: MarketTimeframe) -> StrategyDirection:
    assessments = [
        _item(trend, item)
        for item in _context_timeframes(timeframe)
        if _item(trend, item).status == DataStatus.READY
    ]
    bullish = sum(item.state in {TrendState.BULLISH, TrendState.PROVISIONAL_BULLISH} for item in assessments)
    bearish = sum(item.state in {TrendState.BEARISH, TrendState.PROVISIONAL_BEARISH} for item in assessments)
    if bullish and not bearish:
        return StrategyDirection.LONG
    if bearish and not bullish:
        return StrategyDirection.SHORT
    return StrategyDirection.NEUTRAL


_INACTIVE_LEVELS = {
    LevelLifecycle.BROKEN,
    LevelLifecycle.RETIRED,
    LevelLifecycle.ROLE_FLIP_PENDING,
}


def _zones(levels: SupportResistanceReport, role: LevelRole) -> list[LevelZone]:
    return [
        zone
        for frame in levels.timeframes
        for zone in frame.zones
        if zone.current_role == role and zone.lifecycle not in _INACTIVE_LEVELS
    ]


def _location_zone(
    levels: SupportResistanceReport,
    price: Decimal,
    atr: Decimal,
    direction: StrategyDirection,
    config: StrategyRegistryConfig,
) -> tuple[LevelZone | None, bool]:
    role = LevelRole.SUPPORT if direction == StrategyDirection.LONG else LevelRole.RESISTANCE
    candidates = _zones(levels, role)
    if not candidates:
        return None, False
    buffer = atr * config.location_tolerance_atr
    nearby = [zone for zone in candidates if zone.lower - buffer <= price <= zone.upper + buffer]
    selected = min(nearby or candidates, key=lambda zone: zone.distance_from_spot_pct)
    return selected, bool(nearby)


def _objective_candidates(
    levels: SupportResistanceReport,
    entry: Decimal,
    direction: StrategyDirection,
    target_policy: PersonalTargetPolicy = PersonalTargetPolicy.NEAREST_VALID_THEN_MAJOR,
) -> list[LevelZone]:
    """Return opposing zones in target order, preferring usable structure.

    A nearby weak/weakening level must not force an otherwise valid setup to
    fail.  The risk gate chooses the first candidate that also clears the
    configured minimum R:R; this lets the plan fall through to the next swing
    or major zone without changing the underlying entry logic.
    """
    lifecycle_priority = {
        LevelLifecycle.ESTABLISHED: 0,
        LevelLifecycle.HELD: 1,
        LevelLifecycle.FRESH: 2,
        LevelLifecycle.TESTING: 3,
        LevelLifecycle.FLIPPED_SUPPORT: 4,
        LevelLifecycle.FLIPPED_RESISTANCE: 4,
        LevelLifecycle.WEAKENING: 8,
        LevelLifecycle.BREAK_PENDING: 9,
    }
    if direction == StrategyDirection.LONG:
        candidates = [zone for zone in _zones(levels, LevelRole.RESISTANCE) if zone.lower > entry]
        if target_policy == PersonalTargetPolicy.NEXT_MAJOR_ONLY:
            candidates = [zone for zone in candidates if zone.hierarchy.value in {"HTF_MAJOR", "TIMEFRAME_MAJOR"}]
        return sorted(candidates, key=lambda zone: (zone.lower, lifecycle_priority.get(zone.lifecycle, 10)))
    if direction == StrategyDirection.SHORT:
        candidates = [zone for zone in _zones(levels, LevelRole.SUPPORT) if zone.upper < entry]
        if target_policy == PersonalTargetPolicy.NEXT_MAJOR_ONLY:
            candidates = [zone for zone in candidates if zone.hierarchy.value in {"HTF_MAJOR", "TIMEFRAME_MAJOR"}]
        return sorted(candidates, key=lambda zone: (-zone.upper, lifecycle_priority.get(zone.lifecycle, 10)))
    return []


def _gate(name: str, disposition: SetupGateDisposition, headline: str, *evidence: str) -> StrategyGate:
    return StrategyGate(
        name=name,
        disposition=disposition,
        headline=headline,
        evidence=tuple(item for item in evidence if item),
    )


def _candidate(
    *,
    snapshot: CanonicalMarketSnapshot,
    family: StrategyFamily,
    timeframe: MarketTimeframe,
    regime: StrategyRegime,
    direction: StrategyDirection,
    state: TradeSetupState,
    headline: str,
    reason: str,
    gates: tuple[StrategyGate, ...],
    blockers: tuple[str, ...] = (),
    pending: tuple[str, ...] = (),
    evidence: tuple[str, ...] = (),
    plan: StrategyPricePlan | None = None,
) -> StrategyCandidate:
    frame = _item(snapshot, timeframe)
    return StrategyCandidate(
        candidate_id=_stable_id(
            MULTI_STRATEGY_REGISTRY_VERSION,
            snapshot.snapshot_id,
            family.value,
            timeframe.value,
            direction.value,
            state.value,
            *(item.headline for item in gates),
        ),
        family=family,
        setup_timeframe=timeframe,
        context_timeframes=_context_timeframes(timeframe),
        confirmation_timeframe=timeframe,
        horizon=_horizon(timeframe),
        regime=regime,
        direction=direction,
        state=state,
        headline=headline,
        reason=reason,
        gates=gates,
        plan=plan or StrategyPricePlan(),
        blockers=blockers,
        pending_confirmations=pending,
        evidence=evidence,
        confirmed_through=frame.confirmed_through,
        entry_ready=state == TradeSetupState.ENTRY_READY,
    )


def _ready_or_blocked(
    *,
    snapshot: CanonicalMarketSnapshot,
    family: StrategyFamily,
    timeframe: MarketTimeframe,
    regime: StrategyRegime,
    direction: StrategyDirection,
    entry: Decimal,
    invalidation: Decimal,
    atr: Decimal,
    levels: SupportResistanceReport,
    gates: tuple[StrategyGate, ...],
    headline: str,
    evidence: tuple[str, ...],
    config: StrategyRegistryConfig,
) -> StrategyCandidate:
    stop = (
        invalidation - atr * config.stop_buffer_atr
        if direction == StrategyDirection.LONG
        else invalidation + atr * config.stop_buffer_atr
    )
    risk = entry - stop if direction == StrategyDirection.LONG else stop - entry
    target = None
    target_zone: LevelZone | None = None
    rr = None
    valid_structure = (
        0 < stop <= invalidation < entry
        if direction == StrategyDirection.LONG
        else 0 < entry < invalidation <= stop
        if direction == StrategyDirection.SHORT
        else False
    )
    if valid_structure and risk > 0:
        for zone in _objective_candidates(levels, entry, direction, config.target_policy):
            candidate_target = zone.lower if direction == StrategyDirection.LONG else zone.upper
            reward = candidate_target - entry if direction == StrategyDirection.LONG else entry - candidate_target
            candidate_rr = reward / risk if reward > 0 else None
            if candidate_rr is not None and candidate_rr >= config.minimum_reward_to_risk:
                target = candidate_target
                target_zone = zone
                rr = candidate_rr
                break
    if not valid_structure or risk <= 0:
        reason = "Structural invalidation does not produce valid directional stop geometry."
    elif target is None:
        reason = "No opposing swing/major level provides the configured minimum reward-to-risk."
    elif rr is None or rr < config.minimum_reward_to_risk:
        reason = f"No valid opposing level provides at least 1:{config.minimum_reward_to_risk}."
    else:
        risk_gate = _gate("RISK", SetupGateDisposition.PASS, f"Confirmed geometry provides 1:{_q(rr, '0.01')}")
        return _candidate(
            snapshot=snapshot,
            family=family,
            timeframe=timeframe,
            regime=regime,
            direction=direction,
            state=TradeSetupState.ENTRY_READY,
            headline=headline,
            reason="Every required gate is confirmed on closed-candle evidence.",
            gates=(*gates, risk_gate),
            evidence=evidence,
            plan=StrategyPricePlan(
                entry_price=_q(entry),
                structural_invalidation_price=_q(invalidation),
                buffered_stop_price=_q(stop),
                target_price=_q(target),
                risk_per_share=_q(risk),
                reward_to_risk=_q(rr, "0.01"),
                target_basis=(
                    f"{target_zone.timeframe.value} {target_zone.hierarchy.value} "
                    f"{target_zone.lifecycle.value} {target_zone.current_role.value.lower()}"
                    if target_zone is not None else None
                ),
            ),
        )
    return _candidate(
        snapshot=snapshot,
        family=family,
        timeframe=timeframe,
        regime=regime,
        direction=direction,
        state=TradeSetupState.BLOCKED,
        headline="Trigger confirmed, but risk geometry blocks entry",
        reason=reason,
        gates=(*gates, _gate("RISK", SetupGateDisposition.BLOCK, reason)),
        blockers=(reason,),
        evidence=evidence,
    )


def _unavailable(
    snapshot: CanonicalMarketSnapshot,
    family: StrategyFamily,
    timeframe: MarketTimeframe,
    regime: StrategyRegime,
    reason: str,
) -> StrategyCandidate:
    return _candidate(
        snapshot=snapshot,
        family=family,
        timeframe=timeframe,
        regime=regime,
        direction=StrategyDirection.NEUTRAL,
        state=TradeSetupState.UNAVAILABLE,
        headline="Strategy is unavailable for this lane",
        reason=reason,
        gates=(_gate("DATA", SetupGateDisposition.UNAVAILABLE, reason),),
        blockers=(reason,),
    )


def _recent_event(
    frame: object,
    event: StructureBreakEvent | None,
    bars: int,
) -> bool:
    if event is None:
        return False
    candles = getattr(frame, "confirmed_candles")
    index = next((i for i, candle in enumerate(candles) if candle.candle_id == event.event_candle_id), None)
    return index is not None and index >= len(candles) - bars


def _latest_structure_event(structure_item: object) -> StructureBreakEvent | None:
    events = [
        event
        for layer in (getattr(structure_item, "external", None), getattr(structure_item, "internal", None))
        if layer is not None
        for event in ([layer.latest_event] if layer.latest_event is not None else [])
    ]
    return max(events, key=lambda item: item.confirmed_at) if events else None


def _latest_sweep(liquidity_item: object) -> SweepEvent | None:
    events = [
        event
        for event in (
            getattr(liquidity_item, "latest_bullish_sweep", None),
            getattr(liquidity_item, "latest_bearish_sweep", None),
        )
        if event is not None
    ]
    return max(events, key=lambda item: item.swept_at) if events else None


def _evaluate_liquidity_sweep(
    *, snapshot: CanonicalMarketSnapshot, timeframe: MarketTimeframe, regime: StrategyRegime,
    levels: SupportResistanceReport, liquidity: LiquidityReport, volatility: VolatilityRiskReport,
    config: StrategyRegistryConfig,
) -> StrategyCandidate:
    family = StrategyFamily.LIQUIDITY_SWEEP_PULLBACK
    frame = _item(snapshot, timeframe)
    vol = _item(volatility, timeframe)
    if frame.status != DataStatus.READY or vol.status != DataStatus.READY or vol.atr14 is None:
        return _unavailable(snapshot, family, timeframe, regime, "Confirmed lane candles and ATR are required.")
    event = _latest_sweep(_item(liquidity, timeframe))
    direction = (
        StrategyDirection.LONG if event and event.direction == SweepDirection.BULLISH
        else StrategyDirection.SHORT if event else StrategyDirection.NEUTRAL
    )
    if event is None:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.WATCH,
            headline="Waiting for a confirmed liquidity sweep",
            reason="No confirmed bullish or bearish sweep is active on this lane.",
            gates=(_gate("SWEEP", SetupGateDisposition.WAIT, "No confirmed sweep/reclaim"),),
            pending=("Confirmed liquidity sweep and reclaim",),
        )
    zone, near = _location_zone(levels, frame.confirmed_candles[-1].close, vol.atr14, direction, config)
    reclaimed = event.lifecycle in {PoolLifecycle.RECLAIMED, PoolLifecycle.FOLLOW_THROUGH}
    if not reclaimed or not near or zone is None:
        reason = "Sweep exists, but reclaim and matching support/resistance location are not both confirmed."
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.ARMED,
            headline="Liquidity setup is forming",
            reason=reason,
            gates=(
                _gate("SWEEP", SetupGateDisposition.PASS if reclaimed else SetupGateDisposition.WAIT, "Sweep reclaim confirmed" if reclaimed else "Reclaim close pending"),
                _gate("LOCATION", SetupGateDisposition.PASS if near else SetupGateDisposition.WAIT, "At structural level" if near else "Not at matching structural level"),
            ),
            pending=(reason,),
        )
    latest = frame.confirmed_candles[-1]
    trigger = latest.close > latest.open if direction == StrategyDirection.LONG else latest.close < latest.open
    if not trigger:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.TRIGGER_PENDING,
            headline="Sweep reclaimed; candle trigger pending",
            reason="Wait for a confirmed candle in the reclaimed direction.",
            gates=(
                _gate("SWEEP", SetupGateDisposition.PASS, "Sweep and reclaim confirmed"),
                _gate("LOCATION", SetupGateDisposition.PASS, f"At {zone.timeframe.value} structural zone"),
                _gate("TRIGGER", SetupGateDisposition.WAIT, "Directional candle close pending"),
            ),
            pending=("Directional confirmed candle",),
        )
    return _ready_or_blocked(
        snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
        direction=direction, entry=latest.close, invalidation=event.sweep_extreme,
        atr=vol.atr14, levels=levels,
        gates=(
            _gate("SWEEP", SetupGateDisposition.PASS, "Sweep and reclaim confirmed"),
            _gate("LOCATION", SetupGateDisposition.PASS, f"At {zone.timeframe.value} structural zone"),
            _gate("TRIGGER", SetupGateDisposition.PASS, "Directional candle confirmed"),
        ),
        headline="Liquidity sweep pullback is ready",
        evidence=(f"Sweep boundary {event.swept_boundary}", f"Sweep extreme {event.sweep_extreme}"),
        config=config,
    )


def _evaluate_ema_pullback(
    *, snapshot: CanonicalMarketSnapshot, timeframe: MarketTimeframe, regime: StrategyRegime,
    trend: TrendReport, levels: SupportResistanceReport, volatility: VolatilityRiskReport,
    config: StrategyRegistryConfig,
) -> StrategyCandidate:
    family = StrategyFamily.EMA_TREND_PULLBACK
    frame, trend_item, vol = _item(snapshot, timeframe), _item(trend, timeframe), _item(volatility, timeframe)
    if frame.status != DataStatus.READY or trend_item.status != DataStatus.READY or trend_item.metrics is None or vol.atr14 is None:
        return _unavailable(snapshot, family, timeframe, regime, "Confirmed trend metrics and ATR are required.")
    direction = (
        StrategyDirection.LONG if trend_item.state in {TrendState.BULLISH, TrendState.PROVISIONAL_BULLISH}
        else StrategyDirection.SHORT if trend_item.state in {TrendState.BEARISH, TrendState.PROVISIONAL_BEARISH}
        else StrategyDirection.NEUTRAL
    )
    if direction == StrategyDirection.NEUTRAL:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.BLOCKED,
            headline="EMA pullback requires a directional trend",
            reason="This lane is sideways or transitional.",
            gates=(_gate("TREND", SetupGateDisposition.BLOCK, "No directional trend"),),
            blockers=("Directional trend is absent",),
        )
    latest = frame.confirmed_candles[-1]
    ema20 = trend_item.metrics.ema20
    tolerance = vol.atr14 * config.ema_touch_tolerance_atr
    touched = latest.low <= ema20 + tolerance if direction == StrategyDirection.LONG else latest.high >= ema20 - tolerance
    confirmed = latest.close >= ema20 and latest.close > latest.open if direction == StrategyDirection.LONG else latest.close <= ema20 and latest.close < latest.open
    health_ok = trend_item.health is not None and trend_item.health.state in {
        TrendHealthState.HEALTHY, TrendHealthState.HEALTHY_PULLBACK, TrendHealthState.DEVELOPING,
    }
    if not touched:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.WATCH,
            headline="Trend is present; EMA pullback has not reached the entry area",
            reason="Wait for price to retrace to EMA20/EMA50 support or resistance.",
            gates=(
                _gate("TREND", SetupGateDisposition.PASS if health_ok else SetupGateDisposition.WAIT, "Trend health acceptable" if health_ok else "Trend health needs improvement"),
                _gate("EMA_LOCATION", SetupGateDisposition.WAIT, "EMA20 touch pending", f"EMA20 {ema20}"),
            ),
            pending=("EMA pullback",),
        )
    if not health_ok or not confirmed:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.ARMED,
            headline="EMA pullback reached; confirmation is pending",
            reason="The lane needs a healthy directional close back through EMA20.",
            gates=(
                _gate("TREND", SetupGateDisposition.PASS if health_ok else SetupGateDisposition.WAIT, "Trend health acceptable" if health_ok else "Trend health not acceptable"),
                _gate("EMA_LOCATION", SetupGateDisposition.PASS, "EMA20 pullback reached"),
                _gate("TRIGGER", SetupGateDisposition.PASS if confirmed else SetupGateDisposition.WAIT, "Directional EMA reclaim confirmed" if confirmed else "EMA reclaim close pending"),
            ),
            pending=("Healthy directional EMA reclaim",),
        )
    invalidation = latest.low if direction == StrategyDirection.LONG else latest.high
    return _ready_or_blocked(
        snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
        direction=direction, entry=latest.close, invalidation=invalidation, atr=vol.atr14,
        levels=levels,
        gates=(
            _gate("TREND", SetupGateDisposition.PASS, f"{trend_item.health.state.value if trend_item.health else 'Healthy'} trend"),
            _gate("EMA_LOCATION", SetupGateDisposition.PASS, f"EMA20 {ema20} tested"),
            _gate("TRIGGER", SetupGateDisposition.PASS, "Directional EMA reclaim confirmed"),
        ),
        headline="EMA trend pullback is ready",
        evidence=(f"EMA20 {ema20}", f"Close {latest.close}"), config=config,
    )


def _evaluate_breakout_retest(
    *, snapshot: CanonicalMarketSnapshot, timeframe: MarketTimeframe, regime: StrategyRegime,
    structure: MarketStructureReport, levels: SupportResistanceReport,
    volatility: VolatilityRiskReport, config: StrategyRegistryConfig,
) -> StrategyCandidate:
    family = StrategyFamily.BREAKOUT_RETEST
    frame, structure_item, vol = _item(snapshot, timeframe), _item(structure, timeframe), _item(volatility, timeframe)
    if frame.status != DataStatus.READY or structure_item.status != DataStatus.READY or vol.atr14 is None:
        return _unavailable(snapshot, family, timeframe, regime, "Confirmed structure and ATR are required.")
    event = _latest_structure_event(structure_item)
    if not _recent_event(frame, event, config.recent_event_bars):
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=StrategyDirection.NEUTRAL, state=TradeSetupState.WATCH,
            headline="Waiting for a fresh confirmed structure breakout",
            reason="No recent BOS or CHOCH is available for a retest.",
            gates=(_gate("BREAKOUT", SetupGateDisposition.WAIT, "Fresh structure break pending"),),
            pending=("Confirmed BOS/CHOCH",),
        )
    assert event is not None
    direction = StrategyDirection.LONG if event.direction == StructureDirection.BULLISH else StrategyDirection.SHORT
    latest = frame.confirmed_candles[-1]
    tolerance = vol.atr14 * config.retest_tolerance_atr
    retested = (
        latest.low <= event.broken_level + tolerance and latest.close > event.broken_level and latest.close > latest.open
        if direction == StrategyDirection.LONG
        else latest.high >= event.broken_level - tolerance and latest.close < event.broken_level and latest.close < latest.open
    )
    if not retested:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.ARMED,
            headline="Breakout confirmed; retest is pending",
            reason="Wait for the broken structure level to hold as the opposite role.",
            gates=(
                _gate("BREAKOUT", SetupGateDisposition.PASS, f"{event.kind.value} confirmed at {event.broken_level}"),
                _gate("RETEST", SetupGateDisposition.WAIT, "Role-reversal retest pending"),
            ),
            pending=("Confirmed role-reversal retest",),
        )
    volume_gate = True
    volume_reason = "Volume confirmation not required by profile."
    if config.require_volume_confirmation_for_breakout:
        recent_volumes = [candle.volume for candle in frame.confirmed_candles[-21:-1] if candle.volume is not None]
        baseline = sum(recent_volumes) / len(recent_volumes) if recent_volumes else None
        volume_gate = latest.volume is not None and baseline is not None and latest.volume >= baseline
        volume_reason = (
            f"Breakout retest volume {latest.volume:,} >= baseline {baseline:,.0f}."
            if volume_gate else "Retest candle volume is missing or below its confirmed baseline."
        )
    if not volume_gate:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.ARMED,
            headline="Breakout retest is valid; volume confirmation is pending",
            reason=volume_reason,
            gates=(
                _gate("BREAKOUT", SetupGateDisposition.PASS, f"{event.kind.value} confirmed"),
                _gate("RETEST", SetupGateDisposition.PASS, "Broken level held on retest"),
                _gate("VOLUME", SetupGateDisposition.WAIT, volume_reason),
            ),
            pending=("Confirmed breakout retest volume",),
        )
    invalidation = min(latest.low, event.broken_level) if direction == StrategyDirection.LONG else max(latest.high, event.broken_level)
    return _ready_or_blocked(
        snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
        direction=direction, entry=latest.close, invalidation=invalidation, atr=vol.atr14,
        levels=levels,
        gates=(
            _gate("BREAKOUT", SetupGateDisposition.PASS, f"{event.kind.value} confirmed"),
            _gate("RETEST", SetupGateDisposition.PASS, "Broken level held on retest"),
            _gate("VOLUME", SetupGateDisposition.PASS, volume_reason),
        ),
        headline="Breakout retest is ready",
        evidence=(f"Broken level {event.broken_level}",), config=config,
    )


def _evaluate_range_rotation(
    *, snapshot: CanonicalMarketSnapshot, timeframe: MarketTimeframe, regime: StrategyRegime,
    levels: SupportResistanceReport, volatility: VolatilityRiskReport,
    config: StrategyRegistryConfig,
) -> StrategyCandidate:
    family = StrategyFamily.RANGE_ROTATION
    frame, vol = _item(snapshot, timeframe), _item(volatility, timeframe)
    if frame.status != DataStatus.READY or vol.atr14 is None:
        return _unavailable(snapshot, family, timeframe, regime, "Confirmed candles and ATR are required.")
    if regime != StrategyRegime.RANGE:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=StrategyDirection.NEUTRAL, state=TradeSetupState.BLOCKED,
            headline="Range rotation is disabled outside a range",
            reason="Trend and structure do not classify this lane as range-bound.",
            gates=(_gate("REGIME", SetupGateDisposition.BLOCK, "Range regime absent"),),
            blockers=("Range regime absent",),
        )
    latest = frame.confirmed_candles[-1]
    long_zone, at_support = _location_zone(levels, latest.close, vol.atr14, StrategyDirection.LONG, config)
    short_zone, at_resistance = _location_zone(levels, latest.close, vol.atr14, StrategyDirection.SHORT, config)
    direction = StrategyDirection.LONG if at_support else StrategyDirection.SHORT if at_resistance else StrategyDirection.NEUTRAL
    zone = long_zone if direction == StrategyDirection.LONG else short_zone
    if direction == StrategyDirection.NEUTRAL or zone is None:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.WATCH,
            headline="Range confirmed; price is between boundaries",
            reason="Wait for support or resistance boundary interaction.",
            gates=(
                _gate("REGIME", SetupGateDisposition.PASS, "Range regime confirmed"),
                _gate("LOCATION", SetupGateDisposition.WAIT, "Range boundary not reached"),
            ),
            pending=("Range boundary test",),
        )
    trigger = latest.close > latest.open if direction == StrategyDirection.LONG else latest.close < latest.open
    if not trigger:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.ARMED,
            headline="At range boundary; rejection candle pending",
            reason="Boundary location is valid but directional rejection is not confirmed.",
            gates=(
                _gate("REGIME", SetupGateDisposition.PASS, "Range regime confirmed"),
                _gate("LOCATION", SetupGateDisposition.PASS, f"At {zone.current_role.value.lower()} boundary"),
                _gate("TRIGGER", SetupGateDisposition.WAIT, "Rejection close pending"),
            ),
            pending=("Confirmed boundary rejection",),
        )
    invalidation = zone.invalidation_close if direction == StrategyDirection.LONG else zone.breakout_acceptance_close
    if invalidation is None:
        return _unavailable(snapshot, family, timeframe, regime, "Boundary invalidation is unavailable.")
    return _ready_or_blocked(
        snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
        direction=direction, entry=latest.close, invalidation=invalidation, atr=vol.atr14,
        levels=levels,
        gates=(
            _gate("REGIME", SetupGateDisposition.PASS, "Range regime confirmed"),
            _gate("LOCATION", SetupGateDisposition.PASS, "Range boundary reached"),
            _gate("TRIGGER", SetupGateDisposition.PASS, "Directional rejection confirmed"),
        ),
        headline="Range rotation is ready",
        evidence=(f"Boundary {zone.lower}–{zone.upper}",), config=config,
    )


def _evaluate_htf_reversal(
    *, snapshot: CanonicalMarketSnapshot, timeframe: MarketTimeframe, regime: StrategyRegime,
    levels: SupportResistanceReport, liquidity: LiquidityReport, structure: MarketStructureReport,
    confirmations: CandleConfirmationReport, volatility: VolatilityRiskReport,
    config: StrategyRegistryConfig,
) -> StrategyCandidate:
    family = StrategyFamily.HTF_REVERSAL
    frame, vol = _item(snapshot, timeframe), _item(volatility, timeframe)
    if frame.status != DataStatus.READY or vol.atr14 is None:
        return _unavailable(snapshot, family, timeframe, regime, "Confirmed candles and ATR are required.")
    liquidity_item = _item(liquidity, timeframe)
    structure_item = _item(structure, timeframe)
    confirmation_item = _item(confirmations, timeframe)
    sweep = _latest_sweep(liquidity_item)
    event = _latest_structure_event(structure_item)
    bullish_divergence = any(item.kind.value == "REGULAR_BULLISH" for item in confirmation_item.divergences)
    bearish_divergence = any(item.kind.value == "REGULAR_BEARISH" for item in confirmation_item.divergences)
    bullish_choch = event is not None and event.kind == StructureBreakKind.CHOCH and event.direction == StructureDirection.BULLISH
    bearish_choch = event is not None and event.kind == StructureBreakKind.CHOCH and event.direction == StructureDirection.BEARISH
    direction = (
        StrategyDirection.LONG if sweep and sweep.direction == SweepDirection.BULLISH
        else StrategyDirection.SHORT if sweep else StrategyDirection.NEUTRAL
    )
    if sweep is None:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.WATCH,
            headline="Waiting for an extreme liquidity event",
            reason="HTF reversal requires a sweep at a structural boundary.",
            gates=(_gate("LIQUIDITY", SetupGateDisposition.WAIT, "Extreme sweep pending"),),
            pending=("Structural liquidity sweep",),
        )
    zone, near = _location_zone(levels, frame.confirmed_candles[-1].close, vol.atr14, direction, config)
    reversal_confirmed = (bullish_choch or bullish_divergence) if direction == StrategyDirection.LONG else (bearish_choch or bearish_divergence)
    if not near or zone is None or not reversal_confirmed:
        reason = "Sweep is present, but HTF location plus CHOCH/divergence are not both confirmed."
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.ARMED,
            headline="Reversal evidence is forming",
            reason=reason,
            gates=(
                _gate("LIQUIDITY", SetupGateDisposition.PASS, "Liquidity sweep confirmed"),
                _gate("LOCATION", SetupGateDisposition.PASS if near else SetupGateDisposition.WAIT, "At HTF boundary" if near else "HTF boundary not confirmed"),
                _gate("REVERSAL", SetupGateDisposition.PASS if reversal_confirmed else SetupGateDisposition.WAIT, "CHOCH/divergence confirmed" if reversal_confirmed else "CHOCH or regular divergence pending"),
            ),
            pending=(reason,),
        )
    latest = frame.confirmed_candles[-1]
    return _ready_or_blocked(
        snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
        direction=direction, entry=latest.close, invalidation=sweep.sweep_extreme,
        atr=vol.atr14, levels=levels,
        gates=(
            _gate("LIQUIDITY", SetupGateDisposition.PASS, "Liquidity sweep confirmed"),
            _gate("LOCATION", SetupGateDisposition.PASS, f"At {zone.timeframe.value} structural boundary"),
            _gate("REVERSAL", SetupGateDisposition.PASS, "CHOCH/divergence reversal evidence confirmed"),
        ),
        headline="HTF reversal is ready",
        evidence=(f"Sweep extreme {sweep.sweep_extreme}",), config=config,
    )


def _evaluate_compression(
    *, snapshot: CanonicalMarketSnapshot, timeframe: MarketTimeframe, regime: StrategyRegime,
    formations: CandleFormationReport, levels: SupportResistanceReport,
    volatility: VolatilityRiskReport, context_direction: StrategyDirection,
    config: StrategyRegistryConfig,
) -> StrategyCandidate:
    family = StrategyFamily.COMPRESSION_RELEASE
    frame, formation_item, vol = _item(snapshot, timeframe), _item(formations, timeframe), _item(volatility, timeframe)
    if frame.status != DataStatus.READY or formation_item.status != DataStatus.READY or vol.atr14 is None:
        return _unavailable(snapshot, family, timeframe, regime, "Confirmed formation and ATR data are required.")
    recent = [item for item in formation_item.patterns if item.end_index >= len(frame.confirmed_candles) - 3 and item.family == PatternFamily.COMPRESSION]
    pattern = recent[-1] if recent else None
    if pattern is None:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=context_direction, state=TradeSetupState.WATCH,
            headline="No active compression structure",
            reason="Mother-bar, inside-bar, NR4 or NR7 evidence is not active.",
            gates=(_gate("COMPRESSION", SetupGateDisposition.WAIT, "Compression pattern pending"),),
            pending=("Confirmed compression",),
        )
    breakout_direction = (
        StrategyDirection.LONG if pattern.pattern == CandlePattern.BULLISH_COMPRESSION_BREAKOUT
        else StrategyDirection.SHORT if pattern.pattern == CandlePattern.BEARISH_COMPRESSION_BREAKOUT
        else context_direction
    )
    breakout = pattern.pattern in {CandlePattern.BULLISH_COMPRESSION_BREAKOUT, CandlePattern.BEARISH_COMPRESSION_BREAKOUT}
    aligned = context_direction in {StrategyDirection.NEUTRAL, breakout_direction}
    if not breakout or not aligned or breakout_direction == StrategyDirection.NEUTRAL:
        reason = "Compression is confirmed; directional release aligned with context is pending."
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=breakout_direction, state=TradeSetupState.ARMED,
            headline="Compression is armed",
            reason=reason,
            gates=(
                _gate("COMPRESSION", SetupGateDisposition.PASS, pattern.pattern.value),
                _gate("RELEASE", SetupGateDisposition.PASS if breakout else SetupGateDisposition.WAIT, "Directional release confirmed" if breakout else "Release close pending"),
                _gate("CONTEXT", SetupGateDisposition.PASS if aligned else SetupGateDisposition.BLOCK, "Release aligned" if aligned else "Release conflicts with HTF context"),
            ),
            pending=(reason,),
        )
    latest = frame.confirmed_candles[-1]
    invalidation = latest.low if breakout_direction == StrategyDirection.LONG else latest.high
    return _ready_or_blocked(
        snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
        direction=breakout_direction, entry=latest.close, invalidation=invalidation,
        atr=vol.atr14, levels=levels,
        gates=(
            _gate("COMPRESSION", SetupGateDisposition.PASS, pattern.pattern.value),
            _gate("RELEASE", SetupGateDisposition.PASS, "Directional release confirmed"),
            _gate("CONTEXT", SetupGateDisposition.PASS, "Release aligned with HTF context"),
        ),
        headline="Compression release is ready",
        evidence=(pattern.pattern.value, *pattern.evidence), config=config,
    )


def _evaluate_opening_range(
    *, snapshot: CanonicalMarketSnapshot, timeframe: MarketTimeframe, regime: StrategyRegime,
    levels: SupportResistanceReport, volatility: VolatilityRiskReport,
    config: StrategyRegistryConfig,
) -> StrategyCandidate:
    family = StrategyFamily.OPENING_RANGE_RETEST
    if timeframe != MarketTimeframe.FIFTEEN_MINUTES:
        return _unavailable(snapshot, family, timeframe, regime, "Opening Range is intentionally a 15m intraday strategy.")
    frame, vol = _item(snapshot, timeframe), _item(volatility, timeframe)
    if frame.status != DataStatus.READY or vol.atr14 is None:
        return _unavailable(snapshot, family, timeframe, regime, "Confirmed 15m candles and ATR are required.")
    session_date = frame.confirmed_candles[-1].trading_date
    session = [item for item in frame.confirmed_candles if item.trading_date == session_date]
    if len(session) <= config.opening_range_bars:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=StrategyDirection.NEUTRAL, state=TradeSetupState.WATCH,
            headline="Opening range is still forming",
            reason="Two confirmed 15m candles are required before evaluation.",
            gates=(_gate("OPENING_RANGE", SetupGateDisposition.WAIT, "Opening range incomplete"),),
            pending=("First 30 minutes confirmed",),
        )
    opening = session[: config.opening_range_bars]
    opening_high = max(item.high for item in opening)
    opening_low = min(item.low for item in opening)
    after = session[config.opening_range_bars :]
    long_break = next((item for item in after if item.close > opening_high), None)
    short_break = next((item for item in after if item.close < opening_low), None)
    if long_break is None and short_break is None:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=StrategyDirection.NEUTRAL, state=TradeSetupState.ARMED,
            headline="Opening range is established",
            reason="Wait for a confirmed break and retest.",
            gates=(
                _gate("OPENING_RANGE", SetupGateDisposition.PASS, f"Range {opening_low}–{opening_high}"),
                _gate("BREAKOUT", SetupGateDisposition.WAIT, "Confirmed break pending"),
            ),
            pending=("Opening-range break",),
        )
    direction = StrategyDirection.LONG if long_break is not None and (short_break is None or long_break.end_at <= short_break.end_at) else StrategyDirection.SHORT
    break_candle = long_break if direction == StrategyDirection.LONG else short_break
    assert break_candle is not None
    boundary = opening_high if direction == StrategyDirection.LONG else opening_low
    later = [item for item in after if item.end_at > break_candle.end_at]
    tolerance = vol.atr14 * config.retest_tolerance_atr
    retest = next((
        item for item in later
        if (item.low <= boundary + tolerance and item.close > boundary and item.close > item.open)
        if direction == StrategyDirection.LONG
    ), None) if direction == StrategyDirection.LONG else next((
        item for item in later
        if item.high >= boundary - tolerance and item.close < boundary and item.close < item.open
    ), None)
    if retest is None:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.TRIGGER_PENDING,
            headline="Opening-range breakout confirmed; retest pending",
            reason="The strategy does not chase the initial range break.",
            gates=(
                _gate("OPENING_RANGE", SetupGateDisposition.PASS, f"Range {opening_low}–{opening_high}"),
                _gate("BREAKOUT", SetupGateDisposition.PASS, f"Break at {break_candle.close}"),
                _gate("RETEST", SetupGateDisposition.WAIT, "Retest close pending"),
            ),
            pending=("Opening-range retest",),
        )
    invalidation = opening_low if direction == StrategyDirection.LONG else opening_high
    return _ready_or_blocked(
        snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
        direction=direction, entry=retest.close, invalidation=invalidation,
        atr=vol.atr14, levels=levels,
        gates=(
            _gate("OPENING_RANGE", SetupGateDisposition.PASS, f"Range {opening_low}–{opening_high}"),
            _gate("BREAKOUT", SetupGateDisposition.PASS, "Range break confirmed"),
            _gate("RETEST", SetupGateDisposition.PASS, "Range boundary held on retest"),
        ),
        headline="Opening-range retest is ready",
        evidence=(f"Opening high {opening_high}", f"Opening low {opening_low}"), config=config,
    )


def _session_vwap(candles: list[CanonicalCandle]) -> list[Decimal] | None:
    if not candles or any(item.volume is None for item in candles):
        return None
    total_volume = Decimal("0")
    total_value = Decimal("0")
    result: list[Decimal] = []
    for candle in candles:
        volume = Decimal(candle.volume or 0)
        typical = (candle.high + candle.low + candle.close) / Decimal("3")
        total_volume += volume
        total_value += typical * volume
        if total_volume <= 0:
            return None
        result.append(total_value / total_volume)
    return result


def _evaluate_vwap(
    *, snapshot: CanonicalMarketSnapshot, timeframe: MarketTimeframe, regime: StrategyRegime,
    levels: SupportResistanceReport, volatility: VolatilityRiskReport,
    context_direction: StrategyDirection, config: StrategyRegistryConfig,
) -> StrategyCandidate:
    family = StrategyFamily.VWAP_RECLAIM
    if timeframe != MarketTimeframe.FIFTEEN_MINUTES:
        return _unavailable(snapshot, family, timeframe, regime, "VWAP Reclaim is intentionally a 15m intraday strategy.")
    frame, vol = _item(snapshot, timeframe), _item(volatility, timeframe)
    if frame.status != DataStatus.READY or vol.atr14 is None:
        return _unavailable(snapshot, family, timeframe, regime, "Confirmed 15m candles and ATR are required.")
    session_date = frame.confirmed_candles[-1].trading_date
    session = [item for item in frame.confirmed_candles if item.trading_date == session_date]
    vwaps = _session_vwap(session)
    if vwaps is None or len(session) < 2:
        return _unavailable(snapshot, family, timeframe, regime, "Session volume is required for confirmed VWAP.")
    previous, latest = session[-2], session[-1]
    previous_vwap, current_vwap = vwaps[-2], vwaps[-1]
    long_reclaim = previous.close <= previous_vwap and latest.close > current_vwap and latest.close > latest.open
    short_reclaim = previous.close >= previous_vwap and latest.close < current_vwap and latest.close < latest.open
    direction = StrategyDirection.LONG if long_reclaim else StrategyDirection.SHORT if short_reclaim else context_direction
    aligned = context_direction in {StrategyDirection.NEUTRAL, direction}
    if not (long_reclaim or short_reclaim) or not aligned:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.WATCH,
            headline="VWAP reclaim is not confirmed",
            reason="Wait for a directional 15m close through session VWAP aligned with Daily/1H context.",
            gates=(
                _gate("VWAP", SetupGateDisposition.WAIT, f"Current VWAP {_q(current_vwap)}"),
                _gate("CONTEXT", SetupGateDisposition.PASS if aligned else SetupGateDisposition.BLOCK, "Context aligned" if aligned else "Context conflict"),
            ),
            pending=("Confirmed context-aligned VWAP reclaim",),
        )
    invalidation = latest.low if direction == StrategyDirection.LONG else latest.high
    return _ready_or_blocked(
        snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
        direction=direction, entry=latest.close, invalidation=invalidation,
        atr=vol.atr14, levels=levels,
        gates=(
            _gate("VWAP", SetupGateDisposition.PASS, f"VWAP {_q(current_vwap)} reclaimed"),
            _gate("CONTEXT", SetupGateDisposition.PASS, "Daily/1H context aligned"),
        ),
        headline="VWAP reclaim is ready",
        evidence=(f"VWAP {_q(current_vwap)}",), config=config,
    )


def _evaluate_prior_period(
    *, snapshot: CanonicalMarketSnapshot, timeframe: MarketTimeframe, regime: StrategyRegime,
    liquidity: LiquidityReport, levels: SupportResistanceReport,
    volatility: VolatilityRiskReport, config: StrategyRegistryConfig,
) -> StrategyCandidate:
    family = StrategyFamily.PRIOR_PERIOD_LIQUIDITY
    frame, vol, liquidity_item = _item(snapshot, timeframe), _item(volatility, timeframe), _item(liquidity, timeframe)
    if frame.status != DataStatus.READY or vol.atr14 is None:
        return _unavailable(snapshot, family, timeframe, regime, "Confirmed candles and ATR are required.")
    pools = [
        pool for pool in liquidity_item.pools
        if pool.kind in {PoolKind.PRIOR_PERIOD_HIGH, PoolKind.PRIOR_PERIOD_LOW} and pool.event is not None
    ]
    if not pools:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=StrategyDirection.NEUTRAL, state=TradeSetupState.WATCH,
            headline="Prior-period liquidity is untouched",
            reason="No confirmed prior-period high/low sweep is active.",
            gates=(_gate("PRIOR_PERIOD", SetupGateDisposition.WAIT, "Prior-period sweep pending"),),
            pending=("Prior-period high/low sweep",),
        )
    pool = max(pools, key=lambda item: item.event.swept_at if item.event else item.confirmed_at)
    assert pool.event is not None
    event = pool.event
    direction = StrategyDirection.LONG if event.direction == SweepDirection.BULLISH else StrategyDirection.SHORT
    if event.lifecycle not in {PoolLifecycle.RECLAIMED, PoolLifecycle.FOLLOW_THROUGH}:
        return _candidate(
            snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
            direction=direction, state=TradeSetupState.ARMED,
            headline="Prior-period liquidity swept; reclaim pending",
            reason="A confirmed close back through the prior-period boundary is required.",
            gates=(
                _gate("SWEEP", SetupGateDisposition.PASS, f"{pool.kind.value} swept"),
                _gate("RECLAIM", SetupGateDisposition.WAIT, "Reclaim close pending"),
            ),
            pending=("Prior-period reclaim close",),
        )
    latest = frame.confirmed_candles[-1]
    return _ready_or_blocked(
        snapshot=snapshot, family=family, timeframe=timeframe, regime=regime,
        direction=direction, entry=latest.close, invalidation=event.sweep_extreme,
        atr=vol.atr14, levels=levels,
        gates=(
            _gate("SWEEP", SetupGateDisposition.PASS, f"{pool.kind.value} swept"),
            _gate("RECLAIM", SetupGateDisposition.PASS, "Prior-period boundary reclaimed"),
        ),
        headline="Prior-period liquidity setup is ready",
        evidence=(pool.kind.value, f"Boundary {event.swept_boundary}"), config=config,
    )


def _lane(
    *, snapshot: CanonicalMarketSnapshot, timeframe: MarketTimeframe,
    trend: TrendReport, rsi: RsiMomentumReport, velocity: VelocityReport,
    structure: MarketStructureReport, levels: SupportResistanceReport,
    liquidity: LiquidityReport, formations: CandleFormationReport,
    confirmations: CandleConfirmationReport, volatility: VolatilityRiskReport,
    config: StrategyRegistryConfig,
    personal_profile: PersonalSetupProfile,
) -> TimeframeStrategyLane:
    frame = _item(snapshot, timeframe)
    trend_item = _item(trend, timeframe)
    structure_item = _item(structure, timeframe)
    regime = _regime(trend_item, structure_item)
    context_direction = _context_direction(trend, timeframe)
    candidates = (
        _evaluate_liquidity_sweep(snapshot=snapshot, timeframe=timeframe, regime=regime, levels=levels, liquidity=liquidity, volatility=volatility, config=config),
        _evaluate_ema_pullback(snapshot=snapshot, timeframe=timeframe, regime=regime, trend=trend, levels=levels, volatility=volatility, config=config),
        _evaluate_breakout_retest(snapshot=snapshot, timeframe=timeframe, regime=regime, structure=structure, levels=levels, volatility=volatility, config=config),
        _evaluate_range_rotation(snapshot=snapshot, timeframe=timeframe, regime=regime, levels=levels, volatility=volatility, config=config),
        _evaluate_htf_reversal(snapshot=snapshot, timeframe=timeframe, regime=regime, levels=levels, liquidity=liquidity, structure=structure, confirmations=confirmations, volatility=volatility, config=config),
        _evaluate_compression(snapshot=snapshot, timeframe=timeframe, regime=regime, formations=formations, levels=levels, volatility=volatility, context_direction=context_direction, config=config),
        _evaluate_opening_range(snapshot=snapshot, timeframe=timeframe, regime=regime, levels=levels, volatility=volatility, config=config),
        _evaluate_vwap(snapshot=snapshot, timeframe=timeframe, regime=regime, levels=levels, volatility=volatility, context_direction=context_direction, config=config),
        _evaluate_prior_period(snapshot=snapshot, timeframe=timeframe, regime=regime, liquidity=liquidity, levels=levels, volatility=volatility, config=config),
    )
    short_allowed = personal_profile.allow_short_intraday_or_fno or timeframe not in {
        MarketTimeframe.HOURLY, MarketTimeframe.FIFTEEN_MINUTES,
    }
    if not short_allowed:
        candidates = tuple(
            item if item.direction != StrategyDirection.SHORT or not item.entry_ready else StrategyCandidate.model_validate({
                **item.model_dump(),
                "state": TradeSetupState.BLOCKED,
                "headline": "Short setup blocked by personal profile",
                "reason": "This profile allows long-only intraday and F&O execution.",
                "gates": (*item.gates, _gate("PROFILE", SetupGateDisposition.BLOCK, "Short execution disabled by profile")),
                "plan": StrategyPricePlan(),
                "blockers": (*item.blockers, "Short execution disabled by personal profile"),
                "entry_ready": False,
            })
            for item in candidates
        )
    # Touch RSI/velocity lineage explicitly: they are confirmation context for
    # this report even when a family does not need them as an entry trigger.
    _item(rsi, timeframe)
    _item(velocity, timeframe)
    ready = [
        item for item in candidates
        if item.entry_ready and (short_allowed or item.direction != StrategyDirection.SHORT)
    ]
    directions = {item.direction for item in ready}
    conflict = StrategyDirection.LONG in directions and StrategyDirection.SHORT in directions
    preferred_family_order = tuple(
        family for family in personal_profile.preferred_families
        if family in {item.value for item in StrategyFamily}
    )
    ordered_family_names = (
        *preferred_family_order,
        *(family.value for family in FAMILY_ORDER if family.value not in preferred_family_order),
    )
    family_rank = {StrategyFamily(name): rank for rank, name in enumerate(ordered_family_names)}
    preferred = None if conflict or not ready else min(ready, key=lambda item: family_rank[item.family])
    state_rank = {
        TradeSetupState.ENTRY_READY: 7,
        TradeSetupState.TRIGGER_PENDING: 6,
        TradeSetupState.ARMED: 5,
        TradeSetupState.WATCH: 4,
        TradeSetupState.BLOCKED: 3,
        TradeSetupState.INVALIDATED: 2,
        TradeSetupState.EXPIRED: 1,
        TradeSetupState.UNAVAILABLE: 0,
    }
    focus = max(candidates, key=lambda item: (state_rank[item.state], -family_rank[item.family]))
    if conflict:
        summary = "Conflicting long and short setups are ready; no preferred trade is released."
    elif preferred is not None:
        summary = f"Preferred {timeframe.value} setup: {preferred.family.value} {preferred.direction.value}."
    else:
        summary = f"No {timeframe.value} entry is ready; focus is {focus.family.value} ({focus.state.value})."
    return TimeframeStrategyLane(
        timeframe=timeframe,
        horizon=_horizon(timeframe),
        regime=regime,
        status=frame.status,
        candidates=candidates,
        preferred_candidate_id=preferred.candidate_id if preferred else None,
        focus_candidate_id=focus.candidate_id,
        ready_count=len(ready),
        conflict=conflict,
        summary=summary,
    )


def build_multi_strategy_setup_report(
    *,
    snapshot: CanonicalMarketSnapshot,
    trend: TrendReport,
    rsi: RsiMomentumReport,
    velocity: VelocityReport,
    structure: MarketStructureReport,
    levels: SupportResistanceReport,
    liquidity: LiquidityReport,
    formations: CandleFormationReport,
    confirmations: CandleConfirmationReport,
    volatility: VolatilityRiskReport,
    config: StrategyRegistryConfig = DEFAULT_STRATEGY_REGISTRY_CONFIG,
    personal_profile: PersonalSetupProfile = DEFAULT_PERSONAL_SETUP_PROFILE,
) -> MultiStrategySetupReport:
    # Apply personal policy to resolver knobs only. The underlying evidence
    # engines stay independent, and every alternative family remains visible.
    effective_config = config.model_copy(update={
        "minimum_reward_to_risk": personal_profile.minimum_reward_to_risk,
        "stop_buffer_atr": personal_profile.stop_buffer_atr,
        "recent_event_bars": personal_profile.setup_expiry_bars,
        "target_policy": personal_profile.target_policy,
        "require_volume_confirmation_for_breakout": personal_profile.require_volume_confirmation_for_breakout,
    })
    dependencies = (
        trend.report_id,
        rsi.report_id,
        velocity.report_id,
        structure.report_id,
        levels.report_id,
        liquidity.report_id,
        formations.report_id,
        confirmations.report_id,
        volatility.report_id,
    )
    lanes = tuple(
        _lane(
            snapshot=snapshot,
            timeframe=timeframe,
            trend=trend,
            rsi=rsi,
            velocity=velocity,
            structure=structure,
            levels=levels,
            liquidity=liquidity,
            formations=formations,
            confirmations=confirmations,
            volatility=volatility,
            config=effective_config,
            personal_profile=personal_profile,
        )
        for timeframe in LANE_ORDER
    )
    lane_preference = {MarketTimeframe.DAILY: 0, MarketTimeframe.HOURLY: 1, MarketTimeframe.FIFTEEN_MINUTES: 2}
    preferred_candidates = [
        next(item for item in lane.candidates if item.candidate_id == lane.preferred_candidate_id)
        for lane in lanes
        if lane.preferred_candidate_id is not None
    ]
    directions = {item.direction for item in preferred_candidates}
    global_conflict = StrategyDirection.LONG in directions and StrategyDirection.SHORT in directions
    overall = None if global_conflict or not preferred_candidates else min(
        preferred_candidates,
        key=lambda item: (lane_preference[item.setup_timeframe], FAMILY_ORDER.index(item.family)),
    )
    ready_count = sum(lane.ready_count for lane in lanes)
    status = (
        SnapshotStatus.COMPLETE
        if all(lane.status == DataStatus.READY for lane in lanes)
        else SnapshotStatus.PARTIAL
        if any(lane.status == DataStatus.READY for lane in lanes)
        else SnapshotStatus.UNAVAILABLE
    )
    summary = (
        "Ready setups conflict across horizons; review each lane and do not auto-select a trade."
        if global_conflict
        else f"Overall preferred setup is {overall.family.value} on {overall.setup_timeframe.value}."
        if overall is not None
        else "No entry is ready; each lane shows the closest developing setup."
    )
    report_id = _stable_id(
        MULTI_STRATEGY_REGISTRY_VERSION,
        snapshot.snapshot_id,
        *dependencies,
        *(item.candidate_id for lane in lanes for item in lane.candidates),
    )
    return MultiStrategySetupReport(
        report_id=report_id,
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        lanes=lanes,
        overall_preferred_candidate_id=overall.candidate_id if overall else None,
        total_ready=ready_count,
        dependency_report_ids=dependencies,
        summary=summary,
        personal_profile=personal_profile,
    )
