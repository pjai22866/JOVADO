"""Hard-gated HTF support pullback setup.

This is the first approved JOVADO setup strategy.  It consumes canonical,
confirmed-candle evidence produced by the independent Research v2 engines and
does not fetch data, place orders, or collapse evidence into a score.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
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
)
from app.domains.research_v2.liquidity import (
    LiquidityReport,
    PoolLifecycle,
    SweepDirection,
    SweepEvent,
)
from app.domains.research_v2.multi_timeframe_context import MultiTimeframeContextReport
from app.domains.research_v2.support_resistance import (
    LevelHierarchy,
    LevelLifecycle,
    LevelRole,
    LevelZone,
    SupportResistanceReport,
)
from app.domains.research_v2.trend import (
    TrendBias,
    TrendHealthState,
    TrendReport,
    TrendState,
)
from app.domains.research_v2.versions import HTF_SWEEP_PULLBACK_SETUP_VERSION
from app.domains.research_v2.volatility_risk import VolatilityRiskReport


class TradeSetupState(StrEnum):
    UNAVAILABLE = "UNAVAILABLE"
    WATCH = "WATCH"
    ARMED = "ARMED"
    TRIGGER_PENDING = "TRIGGER_PENDING"
    ENTRY_READY = "ENTRY_READY"
    BLOCKED = "BLOCKED"
    INVALIDATED = "INVALIDATED"
    EXPIRED = "EXPIRED"


class SetupGateDisposition(StrEnum):
    PASS = "PASS"
    WAIT = "WAIT"
    BLOCK = "BLOCK"
    UNAVAILABLE = "UNAVAILABLE"


class SetupGateName(StrEnum):
    DATA_HEALTH = "DATA_HEALTH"
    HTF_TREND = "HTF_TREND"
    HTF_SUPPORT = "HTF_SUPPORT"
    ONE_HOUR_SWEEP_RECLAIM = "ONE_HOUR_SWEEP_RECLAIM"
    FIFTEEN_MINUTE_ENTRY = "FIFTEEN_MINUTE_ENTRY"
    NO_CHASE = "NO_CHASE"
    REWARD_RISK = "REWARD_RISK"
    EVENT_RISK = "EVENT_RISK"


class SetupEntryRoute(StrEnum):
    NONE = "NONE"
    RETEST = "RETEST"
    TRIGGER_HIGH_FALLBACK = "TRIGGER_HIGH_FALLBACK"


class HtfSweepPullbackConfig(ContractModel):
    support_proximity_atr: Decimal = Field(default=Decimal("0.30"), ge=0, le=2)
    retest_tolerance_atr: Decimal = Field(default=Decimal("0.10"), ge=0, le=1)
    no_chase_atr: Decimal = Field(default=Decimal("0.30"), gt=0, le=2)
    structural_stop_buffer_atr: Decimal = Field(default=Decimal("0.25"), ge=0, le=2)
    expiry_hourly_bars: int = Field(default=2, ge=1, le=6)
    minimum_reward_to_risk: Decimal = Field(default=Decimal("2.00"), gt=0, le=10)


DEFAULT_HTF_SWEEP_PULLBACK_CONFIG = HtfSweepPullbackConfig()


class SetupGate(ContractModel):
    name: SetupGateName
    disposition: SetupGateDisposition
    headline: str = Field(min_length=1, max_length=256)
    evidence: tuple[str, ...] = ()


class SetupSupportZone(ContractModel):
    zone_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    lower: Decimal = Field(gt=0)
    upper: Decimal = Field(gt=0)
    hierarchy: LevelHierarchy
    lifecycle: LevelLifecycle
    invalidation_close: Decimal = Field(gt=0)
    distance_from_spot_pct: Decimal = Field(ge=0)


class SetupTrigger(ContractModel):
    event_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    reclaimed_at: datetime
    trigger_candle_id: str = Field(min_length=1, max_length=512)
    trigger_high: Decimal = Field(gt=0)
    trigger_low: Decimal = Field(gt=0)
    trigger_close: Decimal = Field(gt=0)
    swept_boundary: Decimal = Field(gt=0)
    sweep_extreme: Decimal = Field(gt=0)
    expiry_at: datetime


class SetupEntryPlan(ContractModel):
    route: SetupEntryRoute = SetupEntryRoute.NONE
    confirmation_timeframe: MarketTimeframe = MarketTimeframe.FIFTEEN_MINUTES
    confirmation_candle_id: str | None = Field(default=None, max_length=512)
    confirmed_at: datetime | None = None
    entry_price: Decimal | None = Field(default=None, gt=0)
    maximum_chase_price: Decimal | None = Field(default=None, gt=0)
    structural_invalidation_price: Decimal | None = Field(default=None, gt=0)
    buffered_stop_price: Decimal | None = Field(default=None, gt=0)
    target_price: Decimal | None = Field(default=None, gt=0)
    risk_per_share: Decimal | None = Field(default=None, gt=0)
    reward_to_risk: Decimal | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_entry_plan(self) -> SetupEntryPlan:
        released = (
            self.confirmation_candle_id,
            self.confirmed_at,
            self.entry_price,
            self.maximum_chase_price,
            self.structural_invalidation_price,
            self.buffered_stop_price,
            self.target_price,
            self.risk_per_share,
            self.reward_to_risk,
        )
        if self.route == SetupEntryRoute.NONE:
            if any(item is not None for item in released):
                raise ValueError("NONE entry route cannot release order levels")
        elif any(item is None for item in released):
            raise ValueError("confirmed entry route requires complete entry geometry")
        return self


class TradeSetupGate(ContractModel):
    setup_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = HTF_SWEEP_PULLBACK_SETUP_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    strategy: Literal["HTF_SUPPORT_1H_SWEEP_15M_RETEST"] = "HTF_SUPPORT_1H_SWEEP_15M_RETEST"
    direction: Literal["LONG"] = "LONG"
    state: TradeSetupState
    headline: str = Field(min_length=1, max_length=256)
    reason: str = Field(min_length=1, max_length=1024)
    gates: tuple[SetupGate, ...]
    support_zone: SetupSupportZone | None = None
    trigger: SetupTrigger | None = None
    entry: SetupEntryPlan = Field(default_factory=SetupEntryPlan)
    blockers: tuple[str, ...] = ()
    pending_confirmations: tuple[str, ...] = ()
    entry_ready: bool = False
    dependency_report_ids: tuple[str, ...]
    methodology: tuple[str, ...] = (
        "Use confirmed candles only; developing candles remain context.",
        "Require a healthy bullish higher-timeframe context at active Monthly, Weekly, or Daily support.",
        "Require a confirmed 1H sell-side liquidity sweep and reclaim.",
        "Prefer a successful 15m retest; allow a 15m close above the 1H trigger high as fallback.",
        "Reject chased entries beyond 0.30 of 1H ATR and plans below 1:2 reward-to-risk.",
        "Expire an untriggered setup after two subsequent confirmed 1H candles.",
    )
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_state(self) -> TradeSetupGate:
        if self.entry_ready != (self.state == TradeSetupState.ENTRY_READY):
            raise ValueError("entry_ready must match ENTRY_READY state")
        if self.entry_ready and self.entry.route == SetupEntryRoute.NONE:
            raise ValueError("ENTRY_READY requires a released entry route")
        if not self.entry_ready and self.entry.route != SetupEntryRoute.NONE:
            raise ValueError("non-ready setup cannot release entry geometry")
        if tuple(gate.name for gate in self.gates) != tuple(SetupGateName):
            raise ValueError("setup gates must use canonical order")
        return self


def _q(value: Decimal | float, places: str = "0.0001") -> Decimal:
    return Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode()).hexdigest()


def _frame(snapshot: CanonicalMarketSnapshot, timeframe: MarketTimeframe):
    return next(item for item in snapshot.timeframes if item.timeframe == timeframe)


def _gate(
    name: SetupGateName,
    disposition: SetupGateDisposition,
    headline: str,
    *evidence: str,
) -> SetupGate:
    return SetupGate(
        name=name,
        disposition=disposition,
        headline=headline,
        evidence=tuple(item for item in evidence if item),
    )


def _unreleased_entry() -> SetupEntryPlan:
    return SetupEntryPlan()


def _support_candidates(levels: SupportResistanceReport) -> list[LevelZone]:
    inactive = {
        LevelLifecycle.BROKEN,
        LevelLifecycle.RETIRED,
        LevelLifecycle.ROLE_FLIP_PENDING,
    }
    candidates: dict[str, LevelZone] = {}
    for frame in levels.timeframes:
        if frame.timeframe not in {
            MarketTimeframe.MONTHLY,
            MarketTimeframe.WEEKLY,
            MarketTimeframe.DAILY,
        }:
            continue
        for zone in frame.zones:
            if zone.current_role == LevelRole.SUPPORT and zone.lifecycle not in inactive:
                candidates[zone.zone_id] = zone
    return list(candidates.values())


def _support_rank(zone: LevelZone) -> tuple[int, int, int, int, Decimal]:
    hierarchy = {
        LevelHierarchy.HTF_MAJOR: 3,
        LevelHierarchy.TIMEFRAME_MAJOR: 2,
        LevelHierarchy.TACTICAL: 1,
    }[zone.hierarchy]
    timeframe = {
        MarketTimeframe.MONTHLY: 3,
        MarketTimeframe.WEEKLY: 2,
        MarketTimeframe.DAILY: 1,
    }.get(zone.timeframe, 0)
    return (
        hierarchy,
        timeframe,
        zone.strong_reactions,
        len(zone.confluence_timeframes),
        -zone.distance_from_spot_pct,
    )


def _choose_support(
    levels: SupportResistanceReport,
    spot: Decimal,
    atr: Decimal,
    config: HtfSweepPullbackConfig,
) -> tuple[LevelZone | None, bool]:
    candidates = _support_candidates(levels)
    if not candidates:
        return None, False
    buffer = atr * config.support_proximity_atr
    nearby = [
        zone
        for zone in candidates
        if spot >= zone.lower - buffer and spot <= zone.upper + buffer
    ]
    pool = nearby or candidates
    selected = max(pool, key=_support_rank) if nearby else min(
        pool,
        key=lambda zone: zone.distance_from_spot_pct,
    )
    return selected, bool(nearby)


def _healthy_bullish_context(trend: TrendReport) -> tuple[SetupGateDisposition, str, tuple[str, ...]]:
    if trend.multi_timeframe.bias == TrendBias.BEARISH:
        return SetupGateDisposition.BLOCK, "Higher-timeframe bias is bearish", (trend.multi_timeframe.summary,)
    htf = [
        item
        for item in trend.timeframes
        if item.timeframe in {MarketTimeframe.MONTHLY, MarketTimeframe.WEEKLY, MarketTimeframe.DAILY}
        and item.status == DataStatus.READY
    ]
    if not htf:
        return SetupGateDisposition.UNAVAILABLE, "Higher-timeframe trend is unavailable", ()
    bullish = [
        item
        for item in htf
        if item.state in {TrendState.BULLISH, TrendState.PROVISIONAL_BULLISH}
        and item.health is not None
        and item.health.state in {
            TrendHealthState.HEALTHY,
            TrendHealthState.HEALTHY_PULLBACK,
            TrendHealthState.DEVELOPING,
        }
    ]
    if bullish:
        evidence = tuple(
            f"{item.timeframe.value}: {item.state.value}, {item.health.state.value}"
            for item in bullish
            if item.health is not None
        )
        return SetupGateDisposition.PASS, "Healthy bullish HTF context is present", evidence
    bearish = [item for item in htf if item.state in {TrendState.BEARISH, TrendState.PROVISIONAL_BEARISH}]
    if bearish and len(bearish) == len(htf):
        return SetupGateDisposition.BLOCK, "Available higher timeframes are bearish", tuple(
            f"{item.timeframe.value}: {item.state.value}" for item in bearish
        )
    return SetupGateDisposition.WAIT, "HTF trend is not yet a healthy bullish pullback", (trend.multi_timeframe.summary,)


def _hourly_sweep(liquidity: LiquidityReport, support: LevelZone, atr: Decimal) -> SweepEvent | None:
    hourly = next(item for item in liquidity.timeframes if item.timeframe == MarketTimeframe.HOURLY)
    event = hourly.latest_bullish_sweep
    if event is None or event.direction != SweepDirection.BULLISH:
        return None
    if event.lifecycle not in {PoolLifecycle.RECLAIMED, PoolLifecycle.FOLLOW_THROUGH}:
        return None
    linked = support.zone_id in event.context_zone_ids
    proximity = (
        event.swept_boundary >= support.lower - atr * Decimal("0.30")
        and event.swept_boundary <= support.upper + atr * Decimal("0.30")
    )
    return event if linked or proximity else None


def _find_candle(candles: tuple[CanonicalCandle, ...], candle_id: str | None) -> CanonicalCandle | None:
    if candle_id is None:
        return None
    return next((item for item in candles if item.candle_id == candle_id), None)


def _entry_candidate(
    candles: tuple[CanonicalCandle, ...],
    *,
    trigger_end: datetime,
    expiry_at: datetime,
    retest_level: Decimal,
    trigger_high: Decimal,
    atr: Decimal,
    config: HtfSweepPullbackConfig,
) -> tuple[SetupEntryRoute, CanonicalCandle | None]:
    eligible = [item for item in candles if trigger_end < item.end_at <= expiry_at]
    tolerance = atr * config.retest_tolerance_atr
    for candle in eligible:
        if candle.low <= retest_level + tolerance and candle.close >= retest_level and candle.close > candle.open:
            return SetupEntryRoute.RETEST, candle
        if candle.close > trigger_high and candle.close > candle.open:
            return SetupEntryRoute.TRIGGER_HIGH_FALLBACK, candle
    return SetupEntryRoute.NONE, None


def _target_resistance(levels: SupportResistanceReport, entry: Decimal) -> LevelZone | None:
    inactive = {LevelLifecycle.BROKEN, LevelLifecycle.RETIRED, LevelLifecycle.ROLE_FLIP_PENDING}
    candidates = [
        zone
        for frame in levels.timeframes
        for zone in frame.zones
        if zone.current_role == LevelRole.RESISTANCE
        and zone.lifecycle not in inactive
        and zone.lower > entry
    ]
    return min(candidates, key=lambda zone: zone.lower) if candidates else None


def _event_risk_gate(context: MultiTimeframeContextReport) -> SetupGate:
    hourly = next(
        (item for item in context.timeframes if item.timeframe == MarketTimeframe.HOURLY),
        None,
    )
    if hourly is None:
        return _gate(SetupGateName.EVENT_RISK, SetupGateDisposition.UNAVAILABLE, "Event-risk context is unavailable")
    risk = next((item for item in hourly.gates if item.name.value == "RISK"), None)
    if risk is None:
        return _gate(SetupGateName.EVENT_RISK, SetupGateDisposition.UNAVAILABLE, "Event-risk gate is unavailable")
    disposition = SetupGateDisposition(risk.disposition.value)
    return _gate(SetupGateName.EVENT_RISK, disposition, risk.headline, *risk.evidence)


def analyze_htf_sweep_pullback_setup(
    *,
    snapshot: CanonicalMarketSnapshot,
    trend: TrendReport,
    levels: SupportResistanceReport,
    liquidity: LiquidityReport,
    volatility: VolatilityRiskReport,
    context: MultiTimeframeContextReport,
    config: HtfSweepPullbackConfig = DEFAULT_HTF_SWEEP_PULLBACK_CONFIG,
) -> TradeSetupGate:
    dependencies = (
        trend.report_id,
        levels.report_id,
        liquidity.report_id,
        volatility.report_id,
        context.report_id,
    )
    gates: dict[SetupGateName, SetupGate] = {}
    blockers: list[str] = []
    pending: list[str] = []

    hourly_frame = _frame(snapshot, MarketTimeframe.HOURLY)
    fifteen_frame = _frame(snapshot, MarketTimeframe.FIFTEEN_MINUTES)
    hourly_volatility = next(
        item for item in volatility.timeframes if item.timeframe == MarketTimeframe.HOURLY
    )
    if (
        hourly_frame.status != DataStatus.READY
        or fifteen_frame.status != DataStatus.READY
        or not hourly_frame.confirmed_candles
        or not fifteen_frame.confirmed_candles
        or hourly_volatility.status != DataStatus.READY
        or hourly_volatility.atr14 is None
        or hourly_volatility.atr14 <= 0
        or levels.spot is None
    ):
        gates[SetupGateName.DATA_HEALTH] = _gate(
            SetupGateName.DATA_HEALTH,
            SetupGateDisposition.UNAVAILABLE,
            "Confirmed 1H, 15m, spot, and 1H ATR are required",
        )
        for name in tuple(SetupGateName)[1:]:
            gates[name] = _gate(name, SetupGateDisposition.UNAVAILABLE, "Waiting for prerequisite data")
        reason = "The setup cannot be evaluated until confirmed 1H and 15m data plus 1H volatility are available."
        return TradeSetupGate(
            setup_id=_stable_id(HTF_SWEEP_PULLBACK_SETUP_VERSION, snapshot.snapshot_id, *dependencies, "UNAVAILABLE"),
            snapshot_id=snapshot.snapshot_id,
            state=TradeSetupState.UNAVAILABLE,
            headline="Setup data unavailable",
            reason=reason,
            gates=tuple(gates[name] for name in SetupGateName),
            blockers=(reason,),
            dependency_report_ids=dependencies,
        )

    atr = hourly_volatility.atr14
    spot = levels.spot
    gates[SetupGateName.DATA_HEALTH] = _gate(
        SetupGateName.DATA_HEALTH,
        SetupGateDisposition.PASS,
        "Confirmed 1H and 15m setup data is ready",
        f"1H through {hourly_frame.confirmed_through.isoformat() if hourly_frame.confirmed_through else 'unknown'}",
        f"15m through {fifteen_frame.confirmed_through.isoformat() if fifteen_frame.confirmed_through else 'unknown'}",
    )

    trend_disposition, trend_headline, trend_evidence = _healthy_bullish_context(trend)
    gates[SetupGateName.HTF_TREND] = _gate(
        SetupGateName.HTF_TREND,
        trend_disposition,
        trend_headline,
        *trend_evidence,
    )
    if trend_disposition == SetupGateDisposition.BLOCK:
        blockers.append(trend_headline)
    elif trend_disposition != SetupGateDisposition.PASS:
        pending.append(trend_headline)

    support, at_support = _choose_support(levels, spot, atr, config)
    support_contract = None
    if support is None or support.invalidation_close is None:
        gates[SetupGateName.HTF_SUPPORT] = _gate(
            SetupGateName.HTF_SUPPORT,
            SetupGateDisposition.UNAVAILABLE,
            "No active Monthly, Weekly, or Daily support is established",
        )
        pending.append("Wait for a canonical higher-timeframe support zone")
    else:
        support_contract = SetupSupportZone(
            zone_id=support.zone_id,
            timeframe=support.timeframe,
            lower=support.lower,
            upper=support.upper,
            hierarchy=support.hierarchy,
            lifecycle=support.lifecycle,
            invalidation_close=support.invalidation_close,
            distance_from_spot_pct=support.distance_from_spot_pct,
        )
        level_is_valid = (
            support.hierarchy != LevelHierarchy.TACTICAL
            or support.independent_reactions > 0
            or len(support.confluence_timeframes) > 1
        )
        if not at_support:
            disposition = SetupGateDisposition.WAIT
            headline = f"Price is not yet at the selected {support.timeframe.value} support"
            pending.append(headline)
        elif not level_is_valid or support.lifecycle in {LevelLifecycle.WEAKENING, LevelLifecycle.BREAK_PENDING}:
            disposition = SetupGateDisposition.WAIT
            headline = "Support needs stronger hold evidence before arming"
            pending.append(headline)
        else:
            disposition = SetupGateDisposition.PASS
            headline = f"Price is testing valid {support.timeframe.value} support"
        gates[SetupGateName.HTF_SUPPORT] = _gate(
            SetupGateName.HTF_SUPPORT,
            disposition,
            headline,
            f"Zone {support.lower}–{support.upper}",
            f"{support.hierarchy.value}; {support.lifecycle.value}",
        )

    event = None if support is None else _hourly_sweep(liquidity, support, atr)
    trigger_contract = None
    trigger_candle = None
    expiry_at = None
    if event is None:
        gates[SetupGateName.ONE_HOUR_SWEEP_RECLAIM] = _gate(
            SetupGateName.ONE_HOUR_SWEEP_RECLAIM,
            SetupGateDisposition.WAIT,
            "Wait for a confirmed 1H sell-side sweep and reclaim at support",
        )
        pending.append("Confirmed 1H liquidity sweep/reclaim")
    else:
        trigger_candle = _find_candle(hourly_frame.confirmed_candles, event.reclaim_candle_id)
        if trigger_candle is None:
            gates[SetupGateName.ONE_HOUR_SWEEP_RECLAIM] = _gate(
                SetupGateName.ONE_HOUR_SWEEP_RECLAIM,
                SetupGateDisposition.UNAVAILABLE,
                "Sweep reclaim candle is not present in the canonical 1H frame",
            )
            pending.append("Canonical 1H reclaim candle")
        else:
            trigger_index = hourly_frame.confirmed_candles.index(trigger_candle)
            expiry_index = trigger_index + config.expiry_hourly_bars
            expiry_at = (
                hourly_frame.confirmed_candles[expiry_index].end_at
                if expiry_index < len(hourly_frame.confirmed_candles)
                else trigger_candle.end_at + timedelta(hours=config.expiry_hourly_bars)
            )
            trigger_contract = SetupTrigger(
                event_id=event.event_id,
                reclaimed_at=event.reclaimed_at or trigger_candle.end_at,
                trigger_candle_id=trigger_candle.candle_id,
                trigger_high=trigger_candle.high,
                trigger_low=trigger_candle.low,
                trigger_close=trigger_candle.close,
                swept_boundary=event.swept_boundary,
                sweep_extreme=event.sweep_extreme,
                expiry_at=expiry_at,
            )
            gates[SetupGateName.ONE_HOUR_SWEEP_RECLAIM] = _gate(
                SetupGateName.ONE_HOUR_SWEEP_RECLAIM,
                SetupGateDisposition.PASS,
                "Confirmed 1H liquidity sweep and reclaim is present",
                f"Reclaimed {event.swept_boundary} at {trigger_candle.end_at.isoformat()}",
                f"Sweep extreme {event.sweep_extreme}",
            )

    event_risk_gate = _event_risk_gate(context)
    gates[SetupGateName.EVENT_RISK] = event_risk_gate
    if event_risk_gate.disposition == SetupGateDisposition.BLOCK:
        blockers.append(event_risk_gate.headline)

    if event is None or trigger_candle is None or expiry_at is None:
        for name, message in (
            (SetupGateName.FIFTEEN_MINUTE_ENTRY, "15m entry waits for the 1H trigger"),
            (SetupGateName.NO_CHASE, "No-chase check waits for an entry confirmation"),
            (SetupGateName.REWARD_RISK, "Reward-to-risk waits for an entry confirmation"),
        ):
            gates[name] = _gate(name, SetupGateDisposition.WAIT, message)
        if blockers:
            state = TradeSetupState.BLOCKED
            headline = "Setup blocked by higher-timeframe context"
        elif support is not None and at_support:
            state = TradeSetupState.ARMED
            headline = "At support; waiting for 1H sweep/reclaim"
        else:
            state = TradeSetupState.WATCH
            headline = "Watchlist only; waiting for price to reach HTF support"
        reason = blockers[0] if blockers else pending[0] if pending else headline
        return TradeSetupGate(
            setup_id=_stable_id(HTF_SWEEP_PULLBACK_SETUP_VERSION, snapshot.snapshot_id, *dependencies, state.value),
            snapshot_id=snapshot.snapshot_id,
            state=state,
            headline=headline,
            reason=reason,
            gates=tuple(gates[name] for name in SetupGateName),
            support_zone=support_contract,
            blockers=tuple(dict.fromkeys(blockers)),
            pending_confirmations=tuple(dict.fromkeys(pending)),
            dependency_report_ids=dependencies,
        )

    invalidation_close = max(
        event.sweep_extreme,
        support.invalidation_close if support is not None and support.invalidation_close is not None else event.sweep_extreme,
    )
    latest_hourly_close = hourly_frame.confirmed_candles[-1].close
    if latest_hourly_close <= invalidation_close:
        invalid_reason = f"1H close {latest_hourly_close} invalidated the setup below {invalidation_close}"
        blockers.append(invalid_reason)
        for name, message in (
            (SetupGateName.FIFTEEN_MINUTE_ENTRY, invalid_reason),
            (SetupGateName.NO_CHASE, "Entry is not released after invalidation"),
            (SetupGateName.REWARD_RISK, "Risk plan is not released after invalidation"),
        ):
            gates[name] = _gate(name, SetupGateDisposition.BLOCK, message)
        return TradeSetupGate(
            setup_id=_stable_id(HTF_SWEEP_PULLBACK_SETUP_VERSION, snapshot.snapshot_id, *dependencies, "INVALIDATED", event.event_id),
            snapshot_id=snapshot.snapshot_id,
            state=TradeSetupState.INVALIDATED,
            headline="Setup invalidated by confirmed 1H close",
            reason=invalid_reason,
            gates=tuple(gates[name] for name in SetupGateName),
            support_zone=support_contract,
            trigger=trigger_contract,
            blockers=tuple(dict.fromkeys(blockers)),
            pending_confirmations=tuple(dict.fromkeys(pending)),
            dependency_report_ids=dependencies,
        )

    route, confirmation = _entry_candidate(
        fifteen_frame.confirmed_candles,
        trigger_end=trigger_candle.end_at,
        expiry_at=expiry_at,
        retest_level=event.swept_boundary,
        trigger_high=trigger_candle.high,
        atr=atr,
        config=config,
    )
    if confirmation is None:
        expired = fifteen_frame.confirmed_through is not None and fifteen_frame.confirmed_through >= expiry_at
        entry_headline = (
            "Setup expired without a valid 15m entry"
            if expired
            else "Wait for a bullish 15m retest or trigger-high close"
        )
        entry_disposition = SetupGateDisposition.BLOCK if expired else SetupGateDisposition.WAIT
        gates[SetupGateName.FIFTEEN_MINUTE_ENTRY] = _gate(
            SetupGateName.FIFTEEN_MINUTE_ENTRY,
            entry_disposition,
            entry_headline,
            f"Expiry {expiry_at.isoformat()}",
        )
        gates[SetupGateName.NO_CHASE] = _gate(
            SetupGateName.NO_CHASE,
            SetupGateDisposition.WAIT,
            "No-chase check waits for an entry confirmation",
        )
        gates[SetupGateName.REWARD_RISK] = _gate(
            SetupGateName.REWARD_RISK,
            SetupGateDisposition.WAIT,
            "Reward-to-risk waits for an entry confirmation",
        )
        if expired:
            blockers.append(entry_headline)
            state = TradeSetupState.EXPIRED
        elif blockers:
            state = TradeSetupState.BLOCKED
        else:
            pending.append(entry_headline)
            state = TradeSetupState.TRIGGER_PENDING
        return TradeSetupGate(
            setup_id=_stable_id(HTF_SWEEP_PULLBACK_SETUP_VERSION, snapshot.snapshot_id, *dependencies, state.value, event.event_id),
            snapshot_id=snapshot.snapshot_id,
            state=state,
            headline=entry_headline,
            reason=blockers[0] if blockers else entry_headline,
            gates=tuple(gates[name] for name in SetupGateName),
            support_zone=support_contract,
            trigger=trigger_contract,
            blockers=tuple(dict.fromkeys(blockers)),
            pending_confirmations=tuple(dict.fromkeys(pending)),
            dependency_report_ids=dependencies,
        )

    gates[SetupGateName.FIFTEEN_MINUTE_ENTRY] = _gate(
        SetupGateName.FIFTEEN_MINUTE_ENTRY,
        SetupGateDisposition.PASS,
        "15m retest confirmed" if route == SetupEntryRoute.RETEST else "15m trigger-high fallback confirmed",
        f"Confirmation close {confirmation.close} at {confirmation.end_at.isoformat()}",
    )
    entry = confirmation.close
    maximum_chase = trigger_candle.high + atr * config.no_chase_atr
    chased = entry > maximum_chase
    gates[SetupGateName.NO_CHASE] = _gate(
        SetupGateName.NO_CHASE,
        SetupGateDisposition.BLOCK if chased else SetupGateDisposition.PASS,
        "Entry is beyond the no-chase limit" if chased else "Entry is inside the no-chase limit",
        f"Entry {entry}; maximum {maximum_chase}",
    )
    if chased:
        blockers.append("Entry confirmation is more than 0.30 of 1H ATR beyond the trigger high")

    stop = event.sweep_extreme - atr * config.structural_stop_buffer_atr
    target_zone = _target_resistance(levels, entry)
    target = target_zone.lower if target_zone is not None else None
    risk = entry - stop
    reward_to_risk = None if target is None or risk <= 0 else (target - entry) / risk
    risk_pass = target is not None and risk > 0 and reward_to_risk is not None and reward_to_risk >= config.minimum_reward_to_risk
    if target is None:
        risk_headline = "No confirmed resistance objective is available above entry"
        risk_disposition = SetupGateDisposition.UNAVAILABLE
    elif risk <= 0:
        risk_headline = "Structural stop geometry is invalid"
        risk_disposition = SetupGateDisposition.BLOCK
    elif not risk_pass:
        risk_headline = f"Nearest resistance offers only 1:{_q(reward_to_risk or Decimal('0'), '0.01')}"
        risk_disposition = SetupGateDisposition.BLOCK
    else:
        risk_headline = f"Nearest resistance supports 1:{_q(reward_to_risk, '0.01')}"
        risk_disposition = SetupGateDisposition.PASS
    gates[SetupGateName.REWARD_RISK] = _gate(
        SetupGateName.REWARD_RISK,
        risk_disposition,
        risk_headline,
        "" if target is None else f"Target {target}; buffered stop {_q(stop)}",
    )
    if risk_disposition != SetupGateDisposition.PASS:
        blockers.append(risk_headline)

    required_gates = (
        SetupGateName.DATA_HEALTH,
        SetupGateName.HTF_TREND,
        SetupGateName.HTF_SUPPORT,
        SetupGateName.ONE_HOUR_SWEEP_RECLAIM,
        SetupGateName.FIFTEEN_MINUTE_ENTRY,
        SetupGateName.NO_CHASE,
        SetupGateName.REWARD_RISK,
    )
    # Official event context is a veto when it explicitly BLOCKS.  Missing
    # supplemental event data remains visible, but cannot be silently treated
    # as proof that no event exists.
    hard_pass = (
        all(gates[name].disposition == SetupGateDisposition.PASS for name in required_gates)
        and gates[SetupGateName.EVENT_RISK].disposition != SetupGateDisposition.BLOCK
    )
    if not hard_pass:
        return TradeSetupGate(
            setup_id=_stable_id(HTF_SWEEP_PULLBACK_SETUP_VERSION, snapshot.snapshot_id, *dependencies, "BLOCKED", event.event_id, confirmation.candle_id),
            snapshot_id=snapshot.snapshot_id,
            state=TradeSetupState.BLOCKED,
            headline="Entry appeared, but one or more hard gates blocked the trade",
            reason=blockers[0] if blockers else "All setup gates must pass before entry levels are released.",
            gates=tuple(gates[name] for name in SetupGateName),
            support_zone=support_contract,
            trigger=trigger_contract,
            blockers=tuple(dict.fromkeys(blockers)),
            pending_confirmations=tuple(dict.fromkeys(pending)),
            dependency_report_ids=dependencies,
        )

    plan = SetupEntryPlan(
        route=route,
        confirmation_candle_id=confirmation.candle_id,
        confirmed_at=confirmation.end_at,
        entry_price=_q(entry),
        maximum_chase_price=_q(maximum_chase),
        structural_invalidation_price=_q(event.sweep_extreme),
        buffered_stop_price=_q(stop),
        target_price=_q(target),
        risk_per_share=_q(risk),
        reward_to_risk=_q(reward_to_risk, "0.01"),
    )
    return TradeSetupGate(
        setup_id=_stable_id(HTF_SWEEP_PULLBACK_SETUP_VERSION, snapshot.snapshot_id, *dependencies, "ENTRY_READY", event.event_id, confirmation.candle_id),
        snapshot_id=snapshot.snapshot_id,
        state=TradeSetupState.ENTRY_READY,
        headline="Pullback entry is ready on confirmed 15m evidence",
        reason=(
            "Preferred 15m retest confirmed after the 1H sweep/reclaim."
            if route == SetupEntryRoute.RETEST
            else "Fallback 15m close confirmed above the 1H trigger high."
        ),
        gates=tuple(gates[name] for name in SetupGateName),
        support_zone=support_contract,
        trigger=trigger_contract,
        entry=plan,
        entry_ready=True,
        dependency_report_ids=dependencies,
    )
