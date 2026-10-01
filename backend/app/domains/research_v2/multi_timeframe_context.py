"""Rule-gated multi-timeframe research context.

This module composes existing canonical reports.  It does not fetch data,
recalculate indicators, assign a weighted score, or authorize a trade.  Its
job is to make agreement, conflict, missing evidence, and pending confirmation
explicit for every canonical timeframe.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.candle_confirmation import (
    CandleConfirmationReport,
    ConfirmationStatus,
)
from app.domains.research_v2.context_verdicts import (
    ContextDirection,
    SupplementalContextVerdicts,
    TrendAlignment,
)
from app.domains.research_v2.contracts import (
    ContractModel,
    DataStatus,
    MarketTimeframe,
    SnapshotStatus,
    TIMEFRAME_ORDER,
)
from app.domains.research_v2.corporate_events import (
    CorporateEventReport,
    EventAwarenessState,
)
from app.domains.research_v2.fair_value_gaps import (
    FairValueGapReport,
    FvgDirection,
    FvgLifecycle,
)
from app.domains.research_v2.liquidity import (
    LiquidityReport,
    PoolLifecycle,
    SweepDirection,
)
from app.domains.research_v2.market_regime import (
    MarketEnvironment,
    MarketRegimeReport,
)
from app.domains.research_v2.market_structure import (
    MarketStructureReport,
    StructureState,
)
from app.domains.research_v2.order_blocks import (
    OrderBlockDirection,
    OrderBlockLifecycle,
    OrderBlockReport,
)
from app.domains.research_v2.relative_strength import (
    RelativeState,
    RelativeStrengthReport,
)
from app.domains.research_v2.rsi_momentum import (
    PriceMomentumState,
    RsiDirection,
    RsiMomentumReport,
    RsiRegime,
)
from app.domains.research_v2.seasonality import (
    SeasonalTendency,
    SeasonalityReport,
    SeasonalitySampleTier,
)
from app.domains.research_v2.support_resistance import (
    LevelLifecycle,
    LevelRole,
    SupportResistanceReport,
)
from app.domains.research_v2.trend import (
    TrendHealthState,
    TrendReport,
    TrendState,
)
from app.domains.research_v2.velocity import (
    VelocityDirection,
    VelocityPace,
    VelocityReport,
)
from app.domains.research_v2.versions import MULTI_TIMEFRAME_CONTEXT_ENGINE_VERSION
from app.domains.research_v2.volatility_risk import (
    RangeState,
    VolatilityRegime,
    VolatilityRiskReport,
)


class ContextState(StrEnum):
    FAVOURABLE = "FAVOURABLE"
    WAIT_FOR_CONFIRMATION = "WAIT_FOR_CONFIRMATION"
    AVOID = "AVOID"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class ContextBias(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    UNAVAILABLE = "UNAVAILABLE"


class ContextGateName(StrEnum):
    DIRECTION = "DIRECTION"
    STRUCTURE = "STRUCTURE"
    LOCATION = "LOCATION"
    MOMENTUM = "MOMENTUM"
    TRIGGER = "TRIGGER"
    PARTICIPATION = "PARTICIPATION"
    MARKET_CONTEXT = "MARKET_CONTEXT"
    SEASONALITY = "SEASONALITY"
    RISK = "RISK"


GATE_ORDER: tuple[ContextGateName, ...] = tuple(ContextGateName)


class GateDisposition(StrEnum):
    PASS = "PASS"
    WAIT = "WAIT"
    BLOCK = "BLOCK"
    UNAVAILABLE = "UNAVAILABLE"


class ContextGate(ContractModel):
    name: ContextGateName
    disposition: GateDisposition
    headline: str = Field(min_length=1, max_length=160)
    evidence: tuple[str, ...] = ()


class TimeframeDecisionContext(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    confirmed_through: datetime | None = None
    bias: ContextBias
    state: ContextState
    headline: str = Field(min_length=1, max_length=200)
    gates: tuple[ContextGate, ...]
    blockers: tuple[str, ...] = ()
    pending_confirmations: tuple[str, ...] = ()
    supporting_evidence: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_context(self) -> "TimeframeDecisionContext":
        if tuple(gate.name for gate in self.gates) != GATE_ORDER:
            raise ValueError("context gates must use canonical order")
        if self.status == DataStatus.READY:
            if self.state == ContextState.INSUFFICIENT_DATA or self.confirmed_through is None:
                raise ValueError("READY context requires a confirmed state and timestamp")
        elif self.state != ContextState.INSUFFICIENT_DATA:
            raise ValueError("non-READY context must be INSUFFICIENT_DATA")
        if self.state == ContextState.AVOID and not self.blockers:
            raise ValueError("AVOID context requires at least one blocker")
        return self


class MultiTimeframeContextReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = MULTI_TIMEFRAME_CONTEXT_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    trend_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    rsi_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    velocity_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    structure_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    level_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    liquidity_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    fvg_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    order_block_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    candle_confirmation_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    volatility_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    context_verdict_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    relative_strength_report_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    market_regime_report_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    seasonality_report_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    corporate_event_report_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeDecisionContext, ...]
    summary: str = Field(min_length=1, max_length=512)
    methodology: tuple[str, ...] = (
        "Higher and equal timeframes provide context for each lower timeframe.",
        "Price structure and level location are primary; momentum and participation confirm rather than lead.",
        "No weighted score is used. A blocking gate cannot be offset by several passing indicators.",
        "Developing-candle evidence remains provisional and cannot change confirmed context.",
    )
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> "MultiTimeframeContextReport":
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("multi-timeframe context must use canonical timeframe order")
        ready = sum(item.status == DataStatus.READY for item in self.timeframes)
        expected = (
            SnapshotStatus.COMPLETE
            if ready == len(TIMEFRAME_ORDER)
            else SnapshotStatus.PARTIAL
            if ready
            else SnapshotStatus.UNAVAILABLE
        )
        if self.status != expected:
            raise ValueError(f"multi-timeframe context status must be {expected}")
        return self


_BULLISH_TRENDS = {TrendState.BULLISH, TrendState.PROVISIONAL_BULLISH}
_BEARISH_TRENDS = {TrendState.BEARISH, TrendState.PROVISIONAL_BEARISH}
_INACTIVE_LEVELS = {
    LevelLifecycle.BROKEN,
    LevelLifecycle.ROLE_FLIP_PENDING,
    LevelLifecycle.RETIRED,
}
_INACTIVE_FVGS = {FvgLifecycle.FILLED, FvgLifecycle.INVERTED}
_INACTIVE_BLOCKS = {OrderBlockLifecycle.INVALIDATED, OrderBlockLifecycle.ROLE_FLIPPED}
_POSITIVE_MOMENTUM = {
    PriceMomentumState.POSITIVE_EXPANDING,
    PriceMomentumState.NEGATIVE_RECOVERING,
}
_NEGATIVE_MOMENTUM = {
    PriceMomentumState.NEGATIVE_EXPANDING,
    PriceMomentumState.POSITIVE_FADING,
}


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _frame(report: object, timeframe: MarketTimeframe):
    return next(item for item in report.timeframes if item.timeframe == timeframe)


def _gate(
    name: ContextGateName,
    disposition: GateDisposition,
    headline: str,
    *evidence: str,
) -> ContextGate:
    return ContextGate(
        name=name,
        disposition=disposition,
        headline=headline,
        evidence=tuple(item for item in evidence if item),
    )


def _bias_and_direction_gate(trend_frame, structure_frame) -> tuple[ContextBias, ContextGate]:
    trend_bias = (
        ContextBias.BULLISH
        if trend_frame.state in _BULLISH_TRENDS
        else ContextBias.BEARISH
        if trend_frame.state in _BEARISH_TRENDS
        else ContextBias.NEUTRAL
    )
    external = structure_frame.external.state
    conflict = (
        trend_bias == ContextBias.BULLISH and external == StructureState.BEARISH
    ) or (
        trend_bias == ContextBias.BEARISH and external == StructureState.BULLISH
    )
    if conflict:
        return ContextBias.NEUTRAL, _gate(
            ContextGateName.DIRECTION,
            GateDisposition.BLOCK,
            "Trend and external structure conflict",
            f"Trend={trend_frame.state.value}; external structure={external.value}.",
        )
    if trend_bias == ContextBias.NEUTRAL:
        return trend_bias, _gate(
            ContextGateName.DIRECTION,
            GateDisposition.WAIT,
            "No confirmed directional control",
            f"Trend={trend_frame.state.value}; phase={trend_frame.phase.value}.",
        )
    return trend_bias, _gate(
        ContextGateName.DIRECTION,
        GateDisposition.PASS,
        f"{trend_bias.value.title()} directional context",
        f"Trend={trend_frame.state.value}; health={trend_frame.health.state.value}.",
    )


def _structure_gate(bias: ContextBias, structure_frame) -> ContextGate:
    internal = structure_frame.internal.state
    external = structure_frame.external.state
    target = StructureState.BULLISH if bias == ContextBias.BULLISH else StructureState.BEARISH
    opposite = StructureState.BEARISH if target == StructureState.BULLISH else StructureState.BULLISH
    if bias == ContextBias.NEUTRAL:
        return _gate(
            ContextGateName.STRUCTURE,
            GateDisposition.WAIT,
            "Structure needs directional resolution",
            f"Internal={internal.value}; external={external.value}.",
        )
    if external == opposite:
        return _gate(
            ContextGateName.STRUCTURE,
            GateDisposition.BLOCK,
            "External structure opposes the directional context",
            f"Internal={internal.value}; external={external.value}.",
        )
    if internal == target and external in {target, StructureState.RANGE, StructureState.TRANSITION}:
        return _gate(
            ContextGateName.STRUCTURE,
            GateDisposition.PASS,
            "Internal structure confirms direction",
            f"Internal={internal.value}; external={external.value}.",
        )
    return _gate(
        ContextGateName.STRUCTURE,
        GateDisposition.WAIT,
        "Structure confirmation is incomplete",
        f"Internal={internal.value}; external={external.value}.",
    )


def _context_timeframes(timeframe: MarketTimeframe) -> tuple[MarketTimeframe, ...]:
    return TIMEFRAME_ORDER[: TIMEFRAME_ORDER.index(timeframe) + 1]


def _location_gate(
    timeframe: MarketTimeframe,
    bias: ContextBias,
    levels: SupportResistanceReport,
    order_blocks: OrderBlockReport,
    fvgs: FairValueGapReport,
) -> tuple[ContextGate, tuple[str, ...]]:
    if bias == ContextBias.NEUTRAL or levels.spot is None:
        return _gate(
            ContextGateName.LOCATION,
            GateDisposition.WAIT,
            "Directional level location is not established",
        ), ()

    context_frames = _context_timeframes(timeframe)
    supportive_role = LevelRole.SUPPORT if bias == ContextBias.BULLISH else LevelRole.RESISTANCE
    opposing_role = LevelRole.RESISTANCE if supportive_role == LevelRole.SUPPORT else LevelRole.SUPPORT
    zones = [
        zone
        for level_frame in levels.timeframes
        if level_frame.timeframe in context_frames
        for zone in level_frame.zones
        if zone.lifecycle not in _INACTIVE_LEVELS
    ]
    supportive = sorted(
        (zone for zone in zones if zone.current_role == supportive_role),
        key=lambda zone: (zone.distance_from_spot_pct, TIMEFRAME_ORDER.index(zone.timeframe)),
    )
    opposing = sorted(
        (zone for zone in zones if zone.current_role == opposing_role),
        key=lambda zone: (zone.distance_from_spot_pct, TIMEFRAME_ORDER.index(zone.timeframe)),
    )
    nearest = supportive[0] if supportive else None
    nearest_opposing = opposing[0] if opposing else None
    confluence: list[str] = []
    spot = levels.spot

    expected_block_direction = (
        OrderBlockDirection.BULLISH if bias == ContextBias.BULLISH else OrderBlockDirection.BEARISH
    )
    for frame in order_blocks.timeframes:
        if frame.timeframe not in context_frames:
            continue
        block = next(
            (
                item
                for item in reversed(frame.blocks)
                if item.lifecycle not in _INACTIVE_BLOCKS
                and item.direction == expected_block_direction
                and item.full_lower <= spot <= item.full_upper
            ),
            None,
        )
        if block is not None:
            confluence.append(
                f"{frame.timeframe.value} {block.direction.value.lower()} Order Block contains spot ({block.validation.value})."
            )

    expected_fvg_direction = FvgDirection.BULLISH if bias == ContextBias.BULLISH else FvgDirection.BEARISH
    for frame in fvgs.timeframes:
        if frame.timeframe not in context_frames:
            continue
        gap = next(
            (
                item
                for item in reversed(frame.gaps)
                if item.lifecycle not in _INACTIVE_FVGS
                and item.direction == expected_fvg_direction
                and item.lower <= spot <= item.upper
            ),
            None,
        )
        if gap is not None:
            confluence.append(
                f"{frame.timeframe.value} {gap.direction.value.lower()} FVG contains spot ({gap.lifecycle.value})."
            )

    if nearest is not None and float(nearest.distance_from_spot_pct) <= 1.0:
        headline = f"Price is near {nearest.timeframe.value} {supportive_role.value.lower()}"
        evidence = (
            f"Zone {nearest.lower}-{nearest.upper}; lifecycle={nearest.lifecycle.value}; distance={nearest.distance_from_spot_pct}%.",
            *confluence,
        )
        return _gate(ContextGateName.LOCATION, GateDisposition.PASS, headline, *evidence), tuple(confluence)
    if nearest_opposing is not None and float(nearest_opposing.distance_from_spot_pct) <= 0.5:
        return _gate(
            ContextGateName.LOCATION,
            GateDisposition.WAIT,
            f"Price is close to opposing {nearest_opposing.timeframe.value} {opposing_role.value.lower()}",
            f"Zone {nearest_opposing.lower}-{nearest_opposing.upper}; acceptance/invalidation still needs a confirmed close.",
            *confluence,
        ), tuple(confluence)
    if nearest is not None:
        return _gate(
            ContextGateName.LOCATION,
            GateDisposition.WAIT,
            f"Nearest supportive level is {nearest.distance_from_spot_pct}% away",
            f"{nearest.timeframe.value} zone {nearest.lower}-{nearest.upper}; lifecycle={nearest.lifecycle.value}.",
            *confluence,
        ), tuple(confluence)
    return _gate(
        ContextGateName.LOCATION,
        GateDisposition.WAIT,
        "No active supportive level is available",
        *confluence,
    ), tuple(confluence)


def _momentum_gate(bias: ContextBias, rsi_frame, velocity_frame, trend_frame) -> ContextGate:
    if bias == ContextBias.NEUTRAL:
        return _gate(
            ContextGateName.MOMENTUM,
            GateDisposition.WAIT,
            "Momentum has no confirmed directional anchor",
            f"RSI={rsi_frame.rsi14}; velocity={velocity_frame.direction.value}.",
        )
    bullish = bias == ContextBias.BULLISH
    rsi_aligned = (
        rsi_frame.regime == RsiRegime.BULLISH_CONTROL
        or (rsi_frame.regime == RsiRegime.TRANSITION and rsi_frame.direction == RsiDirection.RISING)
    ) if bullish else (
        rsi_frame.regime == RsiRegime.BEARISH_CONTROL
        or (rsi_frame.regime == RsiRegime.TRANSITION and rsi_frame.direction == RsiDirection.FALLING)
    )
    velocity_aligned = velocity_frame.direction == (
        VelocityDirection.UP if bullish else VelocityDirection.DOWN
    )
    velocity_opposed = velocity_frame.direction == (
        VelocityDirection.DOWN if bullish else VelocityDirection.UP
    )
    momentum_aligned = rsi_frame.momentum_state in (
        _POSITIVE_MOMENTUM if bullish else _NEGATIVE_MOMENTUM
    )
    if (
        not rsi_aligned
        and velocity_opposed
        and velocity_frame.pace in {VelocityPace.FAST, VelocityPace.EXTREME}
    ):
        return _gate(
            ContextGateName.MOMENTUM,
            GateDisposition.BLOCK,
            "Fast momentum opposes the directional context",
            f"RSI={rsi_frame.rsi14} ({rsi_frame.regime.value}, {rsi_frame.direction.value}); velocity={velocity_frame.direction.value} {velocity_frame.pace.value}.",
        )
    if rsi_aligned and velocity_aligned and momentum_aligned:
        return _gate(
            ContextGateName.MOMENTUM,
            GateDisposition.PASS,
            "RSI and velocity confirm direction",
            f"RSI={rsi_frame.rsi14}; momentum={rsi_frame.momentum_state.value}; velocity={velocity_frame.direction.value} {velocity_frame.pace.value}.",
        )
    deterioration = trend_frame.health.state in {
        TrendHealthState.WEAKENING,
        TrendHealthState.EXHAUSTED,
        TrendHealthState.REVERSAL_RISK,
    }
    return _gate(
        ContextGateName.MOMENTUM,
        GateDisposition.WAIT,
        "Momentum confirmation is mixed" if not deterioration else "Trend health is deteriorating",
        f"RSI={rsi_frame.rsi14} ({rsi_frame.regime.value}, {rsi_frame.direction.value}); velocity={velocity_frame.direction.value} {velocity_frame.pace.value}; health={trend_frame.health.state.value}.",
    )


def _trigger_gate(
    timeframe: MarketTimeframe,
    bias: ContextBias,
    confirmation: CandleConfirmationReport,
    liquidity: LiquidityReport,
) -> ContextGate:
    confirmation_frame = _frame(confirmation, timeframe)
    setups = sorted(
        confirmation_frame.support_compressions,
        key=lambda item: (item.mother_index, item.setup_id),
    )
    current = setups[-1] if setups else None
    if bias == ContextBias.BULLISH and current is not None:
        if current.status in {ConfirmationStatus.ACTIVATED, ConfirmationStatus.CONFIRMED}:
            return _gate(
                ContextGateName.TRIGGER,
                GateDisposition.PASS,
                f"{current.display_name} is {current.status.value.lower()}",
                *current.evidence,
            )
        if current.status in {
            ConfirmationStatus.CONTEXT_ALIGNED,
            ConfirmationStatus.TRIGGER_PENDING,
            ConfirmationStatus.RAW,
        }:
            return _gate(
                ContextGateName.TRIGGER,
                GateDisposition.WAIT,
                f"{current.display_name} is {current.status.value.lower()}",
                *current.missing_requirements,
            )

    liquidity_frame = _frame(liquidity, timeframe)
    event = (
        liquidity_frame.latest_bullish_sweep
        if bias == ContextBias.BULLISH
        else liquidity_frame.latest_bearish_sweep
        if bias == ContextBias.BEARISH
        else None
    )
    if event is not None and event.lifecycle in {PoolLifecycle.RECLAIMED, PoolLifecycle.FOLLOW_THROUGH}:
        return _gate(
            ContextGateName.TRIGGER,
            GateDisposition.WAIT,
            "Liquidity reclaim exists; candle trigger is still required",
            f"{event.direction.value} sweep at {event.swept_at.isoformat()} is {event.lifecycle.value}.",
        )
    return _gate(
        ContextGateName.TRIGGER,
        GateDisposition.WAIT,
        "No confirmed execution trigger",
        "A level reaction or directional context alone is not an entry trigger.",
    )


def _participation_gate(bias: ContextBias, verdicts: SupplementalContextVerdicts) -> ContextGate:
    available = [
        verdict
        for verdict in (verdicts.delivery, verdicts.fno)
        if verdict.direction != ContextDirection.UNAVAILABLE
    ]
    if not available:
        return _gate(
            ContextGateName.PARTICIPATION,
            GateDisposition.UNAVAILABLE,
            "Delivery and F&O participation are unavailable",
        )
    confirming = [item for item in available if item.trend_alignment == TrendAlignment.CONFIRMS]
    conflicting = [item for item in available if item.trend_alignment == TrendAlignment.CONTRADICTS]
    stale = [item for item in available if item.status == DataStatus.STALE]
    evidence = tuple(f"{item.headline}: {item.summary}" for item in available)
    if confirming and not conflicting and not stale and bias != ContextBias.NEUTRAL:
        return _gate(
            ContextGateName.PARTICIPATION,
            GateDisposition.PASS,
            "Confirmed participation supports the trend",
            *evidence,
        )
    if conflicting:
        return _gate(
            ContextGateName.PARTICIPATION,
            GateDisposition.WAIT,
            "Participation conflicts with the confirmed trend",
            *evidence,
        )
    return _gate(
        ContextGateName.PARTICIPATION,
        GateDisposition.WAIT,
        "Participation is neutral or stale",
        *evidence,
    )


def _market_context_gate(
    timeframe: MarketTimeframe,
    bias: ContextBias,
    relative_strength: RelativeStrengthReport | None,
    market_regime: MarketRegimeReport | None,
) -> ContextGate:
    evidence: list[str] = []
    aligned = False
    opposed = False
    if relative_strength is not None:
        frame = _frame(relative_strength.market, timeframe)
        if frame.status == DataStatus.READY and frame.state is not None:
            evidence.append(f"Relative strength={frame.state.value}; pullback={frame.pullback_state.value}.")
            leading = frame.state in {
                RelativeState.LEADING_AND_IMPROVING,
                RelativeState.LEADING_BUT_FADING,
                RelativeState.OUTPERFORMING_MOMENTUM_UNAVAILABLE,
            }
            lagging = frame.state in {
                RelativeState.LAGGING_AND_WEAKENING,
                RelativeState.LAGGING_BUT_IMPROVING,
                RelativeState.UNDERPERFORMING_MOMENTUM_UNAVAILABLE,
            }
            aligned = aligned or (bias == ContextBias.BULLISH and leading) or (bias == ContextBias.BEARISH and lagging)
            opposed = opposed or (bias == ContextBias.BULLISH and lagging) or (bias == ContextBias.BEARISH and leading)
    if market_regime is not None:
        environment = market_regime.top_down.environment
        evidence.append(f"Market environment={environment.value}; {market_regime.top_down.summary}")
        aligned = aligned or (
            bias == ContextBias.BULLISH and environment == MarketEnvironment.SUPPORTIVE
        ) or (
            bias == ContextBias.BEARISH and environment == MarketEnvironment.DEFENSIVE
        )
        opposed = opposed or (
            bias == ContextBias.BULLISH and environment == MarketEnvironment.DEFENSIVE
        ) or (
            bias == ContextBias.BEARISH and environment == MarketEnvironment.SUPPORTIVE
        )
    if not evidence:
        return _gate(
            ContextGateName.MARKET_CONTEXT,
            GateDisposition.UNAVAILABLE,
            "Benchmark and market-regime context are unavailable",
        )
    if opposed:
        return _gate(
            ContextGateName.MARKET_CONTEXT,
            GateDisposition.WAIT,
            "Broader market context is not aligned",
            *evidence,
        )
    if aligned:
        return _gate(
            ContextGateName.MARKET_CONTEXT,
            GateDisposition.PASS,
            "Broader market context is aligned",
            *evidence,
        )
    return _gate(
        ContextGateName.MARKET_CONTEXT,
        GateDisposition.WAIT,
        "Broader market context is mixed",
        *evidence,
    )


def _seasonality_gate(bias: ContextBias, seasonality: SeasonalityReport | None) -> ContextGate:
    if seasonality is None:
        return _gate(
            ContextGateName.SEASONALITY,
            GateDisposition.UNAVAILABLE,
            "Seasonality context was not supplied",
        )
    profile = seasonality.current_month_profile
    evidence = (
        f"{profile.month_name}: {profile.tendency.value}; sample tier={profile.sample_tier.value}; n={profile.sample_size}.",
    )
    if profile.sample_tier == SeasonalitySampleTier.INSUFFICIENT:
        return _gate(
            ContextGateName.SEASONALITY,
            GateDisposition.UNAVAILABLE,
            "Current-month seasonality has insufficient samples",
            *evidence,
        )
    aligned = (
        bias == ContextBias.BULLISH and profile.tendency == SeasonalTendency.POSITIVE_TENDENCY
    ) or (
        bias == ContextBias.BEARISH and profile.tendency == SeasonalTendency.NEGATIVE_TENDENCY
    )
    if aligned and profile.sample_tier == SeasonalitySampleTier.ESTABLISHED:
        return _gate(
            ContextGateName.SEASONALITY,
            GateDisposition.PASS,
            "Established seasonality aligns with direction",
            *evidence,
        )
    return _gate(
        ContextGateName.SEASONALITY,
        GateDisposition.WAIT,
        "Seasonality is secondary or not directionally aligned",
        *evidence,
    )


def _risk_gate(
    risk_frame,
    corporate_events: CorporateEventReport | None,
) -> ContextGate:
    evidence = [
        f"Volatility={risk_frame.volatility_regime.value}; range={risk_frame.range_state.value}; ATR={risk_frame.atr_percent}%.",
    ]
    if risk_frame.volatility_regime == VolatilityRegime.EXTREME or risk_frame.range_state == RangeState.SHOCK:
        return _gate(
            ContextGateName.RISK,
            GateDisposition.BLOCK,
            "Extreme volatility or shock range",
            *evidence,
        )
    if corporate_events is not None:
        evidence.append(f"Corporate-event awareness={corporate_events.awareness_state.value}.")
        if corporate_events.rebase_required:
            return _gate(
                ContextGateName.RISK,
                GateDisposition.BLOCK,
                "Price history requires corporate-action rebasing",
                *evidence,
            )
        if corporate_events.awareness_state in {
            EventAwarenessState.EVENT_TODAY,
            EventAwarenessState.EVENT_UPCOMING,
        }:
            return _gate(
                ContextGateName.RISK,
                GateDisposition.WAIT,
                "Official corporate event risk is active",
                *evidence,
            )
    else:
        evidence.append("Official corporate-event context was not supplied.")
        return _gate(
            ContextGateName.RISK,
            GateDisposition.WAIT,
            "Official corporate-event risk is unknown",
            *evidence,
        )
    if corporate_events.status != DataStatus.READY:
        return _gate(
            ContextGateName.RISK,
            GateDisposition.WAIT,
            "Official corporate-event data is not current",
            *evidence,
        )
    if risk_frame.volatility_regime == VolatilityRegime.ELEVATED or risk_frame.range_state == RangeState.EXPANDED:
        return _gate(
            ContextGateName.RISK,
            GateDisposition.WAIT,
            "Volatility requires wider risk allowance",
            *evidence,
        )
    return _gate(
        ContextGateName.RISK,
        GateDisposition.PASS,
        "Confirmed volatility is not extreme",
        *evidence,
    )


def _unavailable_context(timeframe: MarketTimeframe, missing: tuple[str, ...]) -> TimeframeDecisionContext:
    gates = tuple(
        _gate(name, GateDisposition.UNAVAILABLE, "Required confirmed data is unavailable", *missing)
        for name in GATE_ORDER
    )
    return TimeframeDecisionContext(
        timeframe=timeframe,
        status=DataStatus.INSUFFICIENT_DATA,
        bias=ContextBias.UNAVAILABLE,
        state=ContextState.INSUFFICIENT_DATA,
        headline="Insufficient confirmed data for this timeframe",
        gates=gates,
        pending_confirmations=missing,
    )


def build_multi_timeframe_context(
    *,
    trend: TrendReport,
    rsi_momentum: RsiMomentumReport,
    velocity: VelocityReport,
    structure: MarketStructureReport,
    levels: SupportResistanceReport,
    liquidity: LiquidityReport,
    fair_value_gaps: FairValueGapReport,
    order_blocks: OrderBlockReport,
    candle_confirmation: CandleConfirmationReport,
    volatility_risk: VolatilityRiskReport,
    context_verdicts: SupplementalContextVerdicts,
    relative_strength: RelativeStrengthReport | None = None,
    market_regime: MarketRegimeReport | None = None,
    seasonality: SeasonalityReport | None = None,
    corporate_events: CorporateEventReport | None = None,
) -> MultiTimeframeContextReport:
    """Compose rule-gated context from already-computed canonical evidence."""

    source_ids = {
        trend.snapshot_id,
        rsi_momentum.snapshot_id,
        velocity.snapshot_id,
        structure.snapshot_id,
        levels.snapshot_id,
        liquidity.snapshot_id,
        fair_value_gaps.snapshot_id,
        order_blocks.snapshot_id,
        candle_confirmation.snapshot_id,
        volatility_risk.snapshot_id,
        context_verdicts.snapshot_id,
    }
    optional_snapshot_reports = (relative_strength, seasonality, corporate_events)
    source_ids.update(report.snapshot_id for report in optional_snapshot_reports if report is not None)
    if len(source_ids) != 1:
        raise ValueError("all multi-timeframe context inputs must share one snapshot")

    contexts: list[TimeframeDecisionContext] = []
    for timeframe in TIMEFRAME_ORDER:
        trend_frame = _frame(trend, timeframe)
        rsi_frame = _frame(rsi_momentum, timeframe)
        velocity_frame = _frame(velocity, timeframe)
        structure_frame = _frame(structure, timeframe)
        risk_frame = _frame(volatility_risk, timeframe)
        required = {
            "trend": trend_frame.status,
            "market structure": structure_frame.status,
            "RSI/momentum": rsi_frame.status,
            "velocity": velocity_frame.status,
            "volatility/risk": risk_frame.status,
        }
        missing = tuple(f"{name}: {status.value}" for name, status in required.items() if status != DataStatus.READY)
        if missing:
            contexts.append(_unavailable_context(timeframe, missing))
            continue

        bias, direction_gate = _bias_and_direction_gate(trend_frame, structure_frame)
        structure_gate = _structure_gate(bias, structure_frame)
        location_gate, location_confluence = _location_gate(
            timeframe,
            bias,
            levels,
            order_blocks,
            fair_value_gaps,
        )
        momentum_gate = _momentum_gate(bias, rsi_frame, velocity_frame, trend_frame)
        trigger_gate = _trigger_gate(timeframe, bias, candle_confirmation, liquidity)
        participation_gate = _participation_gate(bias, context_verdicts)
        market_gate = _market_context_gate(timeframe, bias, relative_strength, market_regime)
        seasonality_gate = _seasonality_gate(bias, seasonality)
        risk_gate = _risk_gate(risk_frame, corporate_events)
        gates = (
            direction_gate,
            structure_gate,
            location_gate,
            momentum_gate,
            trigger_gate,
            participation_gate,
            market_gate,
            seasonality_gate,
            risk_gate,
        )
        blockers = tuple(gate.headline for gate in gates if gate.disposition == GateDisposition.BLOCK)
        pending = tuple(
            gate.headline
            for gate in gates
            if gate.disposition in {GateDisposition.WAIT, GateDisposition.UNAVAILABLE}
        )
        core_gate_names = {
            ContextGateName.DIRECTION,
            ContextGateName.STRUCTURE,
            ContextGateName.LOCATION,
            ContextGateName.MOMENTUM,
            ContextGateName.TRIGGER,
            ContextGateName.RISK,
        }
        core_pass = all(
            gate.disposition == GateDisposition.PASS
            for gate in gates
            if gate.name in core_gate_names
        )
        state = (
            ContextState.AVOID
            if blockers
            else ContextState.FAVOURABLE
            if core_pass
            else ContextState.WAIT_FOR_CONFIRMATION
        )
        headline = (
            "Blocking conflict or risk is present"
            if state == ContextState.AVOID
            else "Core confirmed context is aligned"
            if state == ContextState.FAVOURABLE
            else "Context exists, but confirmation is incomplete"
        )
        timestamps = (
            trend_frame.confirmed_through,
            structure_frame.confirmed_through,
            rsi_frame.confirmed_through,
            velocity_frame.confirmed_through,
            risk_frame.confirmed_through,
        )
        contexts.append(
            TimeframeDecisionContext(
                timeframe=timeframe,
                status=DataStatus.READY,
                confirmed_through=min(item for item in timestamps if item is not None),
                bias=bias,
                state=state,
                headline=headline,
                gates=gates,
                blockers=blockers,
                pending_confirmations=pending,
                supporting_evidence=location_confluence,
            )
        )

    ready = sum(item.status == DataStatus.READY for item in contexts)
    status = (
        SnapshotStatus.COMPLETE
        if ready == len(TIMEFRAME_ORDER)
        else SnapshotStatus.PARTIAL
        if ready
        else SnapshotStatus.UNAVAILABLE
    )
    counts = {state: sum(item.state == state for item in contexts) for state in ContextState}
    summary = (
        f"{counts[ContextState.FAVOURABLE]} favourable, "
        f"{counts[ContextState.WAIT_FOR_CONFIRMATION]} waiting, "
        f"{counts[ContextState.AVOID]} avoid, and "
        f"{counts[ContextState.INSUFFICIENT_DATA]} insufficient timeframe contexts."
    )
    report_ids = (
        trend.report_id,
        rsi_momentum.report_id,
        velocity.report_id,
        structure.report_id,
        levels.report_id,
        liquidity.report_id,
        fair_value_gaps.report_id,
        order_blocks.report_id,
        candle_confirmation.report_id,
        volatility_risk.report_id,
        context_verdicts.report_id,
        relative_strength.report_id if relative_strength else "missing:relative_strength",
        market_regime.report_id if market_regime else "missing:market_regime",
        seasonality.report_id if seasonality else "missing:seasonality",
        corporate_events.report_id if corporate_events else "missing:corporate_events",
    )
    return MultiTimeframeContextReport(
        report_id=_stable_id(MULTI_TIMEFRAME_CONTEXT_ENGINE_VERSION, *report_ids),
        snapshot_id=trend.snapshot_id,
        trend_report_id=trend.report_id,
        rsi_report_id=rsi_momentum.report_id,
        velocity_report_id=velocity.report_id,
        structure_report_id=structure.report_id,
        level_report_id=levels.report_id,
        liquidity_report_id=liquidity.report_id,
        fvg_report_id=fair_value_gaps.report_id,
        order_block_report_id=order_blocks.report_id,
        candle_confirmation_report_id=candle_confirmation.report_id,
        volatility_report_id=volatility_risk.report_id,
        context_verdict_report_id=context_verdicts.report_id,
        relative_strength_report_id=relative_strength.report_id if relative_strength else None,
        market_regime_report_id=market_regime.report_id if market_regime else None,
        seasonality_report_id=seasonality.report_id if seasonality else None,
        corporate_event_report_id=corporate_events.report_id if corporate_events else None,
        instrument_id=trend.instrument_id,
        symbol=trend.symbol,
        as_of=trend.as_of,
        status=status,
        timeframes=tuple(contexts),
        summary=summary,
    )
