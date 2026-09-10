from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from statistics import median, stdev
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
from app.domains.research_v2.indicators import rounded, true_ranges, wilder_average
from app.domains.research_v2.versions import VOLATILITY_RISK_ENGINE_VERSION


class VolatilityHistoryTier(StrEnum):
    MINIMAL = "MINIMAL"
    STANDARD = "STANDARD"
    DEEP = "DEEP"


class VolatilityRegime(StrEnum):
    COMPRESSED = "COMPRESSED"
    NORMAL = "NORMAL"
    ELEVATED = "ELEVATED"
    EXTREME = "EXTREME"
    HISTORY_LIMITED = "HISTORY_LIMITED"


class RangeState(StrEnum):
    COMPRESSED = "COMPRESSED"
    NORMAL = "NORMAL"
    EXPANDED = "EXPANDED"
    SHOCK = "SHOCK"


class RiskDirection(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"


class StopDistanceState(StrEnum):
    TOO_TIGHT_FOR_NORMAL_NOISE = "TOO_TIGHT_FOR_NORMAL_NOISE"
    WITHIN_CONFIGURED_RANGE = "WITHIN_CONFIGURED_RANGE"
    WIDE = "WIDE"
    EXTREME = "EXTREME"
    UNAVAILABLE = "UNAVAILABLE"


class RewardFeasibility(StrEnum):
    BELOW_ONE_R = "BELOW_ONE_R"
    BETWEEN_ONE_AND_TWO_R = "BETWEEN_ONE_AND_TWO_R"
    AT_LEAST_TWO_R = "AT_LEAST_TWO_R"
    OBJECTIVE_NOT_SUPPLIED = "OBJECTIVE_NOT_SUPPLIED"
    UNAVAILABLE = "UNAVAILABLE"


class VolatilityRiskConfig(ContractModel):
    atr_period: int = Field(default=14, ge=2, le=100)
    realized_lookback: int = Field(default=20, ge=5, le=252)
    range_baseline: int = Field(default=20, ge=5, le=100)
    gap_lookback: int = Field(default=40, ge=5, le=252)
    regime_minimum_samples: int = Field(default=20, ge=10, le=100)
    standard_history: int = Field(default=30, ge=15, le=250)
    deep_history: int = Field(default=60, ge=30, le=500)
    compressed_percentile_at: Decimal = Field(default=Decimal("20"), ge=0, le=100)
    elevated_percentile_at: Decimal = Field(default=Decimal("80"), ge=0, le=100)
    extreme_percentile_at: Decimal = Field(default=Decimal("95"), ge=0, le=100)
    compressed_range_ratio: Decimal = Field(default=Decimal("0.60"), gt=0)
    expanded_range_ratio: Decimal = Field(default=Decimal("1.50"), gt=0)
    shock_range_ratio: Decimal = Field(default=Decimal("2.50"), gt=0)
    meaningful_gap_atr: Decimal = Field(default=Decimal("0.50"), gt=0)
    structural_buffer_atr: Decimal = Field(default=Decimal("0.25"), ge=0, le=2)
    minimum_stop_atr: Decimal = Field(default=Decimal("0.75"), gt=0)
    normal_stop_max_atr: Decimal = Field(default=Decimal("2.00"), gt=0)
    wide_stop_max_atr: Decimal = Field(default=Decimal("3.00"), gt=0)

    @model_validator(mode="after")
    def validate_boundaries(self) -> VolatilityRiskConfig:
        percentiles = (
            self.compressed_percentile_at,
            self.elevated_percentile_at,
            self.extreme_percentile_at,
        )
        if percentiles != tuple(sorted(percentiles)) or len(set(percentiles)) != 3:
            raise ValueError("volatility regime percentiles must be strictly increasing")
        ranges = (
            self.compressed_range_ratio,
            self.expanded_range_ratio,
            self.shock_range_ratio,
        )
        if ranges != tuple(sorted(ranges)) or len(set(ranges)) != 3:
            raise ValueError("range-state boundaries must be strictly increasing")
        stops = (
            self.minimum_stop_atr,
            self.normal_stop_max_atr,
            self.wide_stop_max_atr,
        )
        if stops != tuple(sorted(stops)) or len(set(stops)) != 3:
            raise ValueError("stop-distance boundaries must be strictly increasing")
        if self.standard_history >= self.deep_history:
            raise ValueError("standard_history must be below deep_history")
        return self


DEFAULT_VOLATILITY_RISK_CONFIG = VolatilityRiskConfig()


class RiskScenario(ContractModel):
    scenario_id: str = Field(min_length=1, max_length=256)
    timeframe: MarketTimeframe
    direction: RiskDirection
    entry_price: Decimal = Field(gt=0)
    structural_invalidation_price: Decimal = Field(gt=0)
    objective_price: Decimal | None = Field(default=None, gt=0)
    reference_level_id: str | None = Field(default=None, max_length=256)

    @model_validator(mode="after")
    def validate_geometry(self) -> RiskScenario:
        if self.direction == RiskDirection.LONG:
            if self.structural_invalidation_price >= self.entry_price:
                raise ValueError("long structural invalidation must be below entry")
            if self.objective_price is not None and self.objective_price <= self.entry_price:
                raise ValueError("long objective must be above entry")
        else:
            if self.structural_invalidation_price <= self.entry_price:
                raise ValueError("short structural invalidation must be above entry")
            if self.objective_price is not None and self.objective_price >= self.entry_price:
                raise ValueError("short objective must be below entry")
        return self


class VolatilityRiskRequest(ContractModel):
    snapshot: CanonicalMarketSnapshot
    scenarios: tuple[RiskScenario, ...] = ()

    @model_validator(mode="after")
    def validate_scenarios(self) -> VolatilityRiskRequest:
        identifiers = tuple(item.scenario_id for item in self.scenarios)
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("scenario IDs must be unique")
        return self


class GapRiskContext(ContractModel):
    observations: int = Field(ge=0)
    atr_comparable_observations: int = Field(default=0, ge=0)
    current_gap_pct: Decimal | None = None
    current_gap_atr: Decimal | None = None
    median_absolute_gap_pct: Decimal | None = Field(default=None, ge=0)
    percentile_90_absolute_gap_pct: Decimal | None = Field(default=None, ge=0)
    maximum_absolute_gap_pct: Decimal | None = Field(default=None, ge=0)
    meaningful_gap_frequency_pct: Decimal | None = Field(default=None, ge=0, le=100)
    meaningful_gap_threshold_atr: Decimal = Field(gt=0)


class DevelopingVolatilityPulse(ContractModel):
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    provisional_true_range: Decimal = Field(ge=0)
    provisional_true_range_atr: Decimal | None = Field(default=None, ge=0)
    provisional_gap_pct: Decimal | None = None
    decision_eligible: Literal[False] = False
    message: str = "Developing range and gap are provisional and cannot replace confirmed volatility."


class TimeframeVolatilityRisk(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    candles_used: int = Field(ge=0)
    required_candles: int = Field(ge=1)
    confirmed_through: datetime | None = None
    history_tier: VolatilityHistoryTier | None = None
    reference_price: Decimal | None = Field(default=None, gt=0)
    atr14: Decimal | None = Field(default=None, ge=0)
    atr_percent: Decimal | None = Field(default=None, ge=0)
    realized_volatility_per_bar_pct: Decimal | None = Field(default=None, ge=0)
    realized_observations: int = Field(default=0, ge=0)
    volatility_regime: VolatilityRegime | None = None
    atr_percent_percentile: Decimal | None = Field(default=None, ge=0, le=100)
    current_true_range: Decimal | None = Field(default=None, ge=0)
    current_true_range_atr: Decimal | None = Field(default=None, ge=0)
    range_state: RangeState | None = None
    range_baseline_median: Decimal | None = Field(default=None, ge=0)
    gap_risk: GapRiskContext
    one_atr_price_distance: Decimal | None = Field(default=None, ge=0)
    structural_buffer_price: Decimal | None = Field(default=None, ge=0)
    developing_pulse: DevelopingVolatilityPulse | None = None
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_assessment(self) -> TimeframeVolatilityRisk:
        essential = (
            self.history_tier,
            self.reference_price,
            self.atr14,
            self.atr_percent,
            self.volatility_regime,
            self.current_true_range,
            self.current_true_range_atr,
            self.range_state,
            self.range_baseline_median,
            self.one_atr_price_distance,
            self.structural_buffer_price,
        )
        if self.status == DataStatus.READY:
            if any(item is None for item in essential) or self.confirmed_through is None:
                raise ValueError("READY volatility assessment requires confirmed core metrics")
            if self.reason is not None:
                raise ValueError("READY volatility assessment cannot carry a reason")
        else:
            if any(item is not None for item in essential):
                raise ValueError("non-READY volatility assessment cannot expose confirmed metrics")
            if self.reason is None:
                raise ValueError("non-READY volatility assessment requires a reason")
        return self


class ScenarioRiskAssessment(ContractModel):
    scenario_id: str
    timeframe: MarketTimeframe
    direction: RiskDirection
    status: DataStatus
    entry_price: Decimal = Field(gt=0)
    structural_invalidation_price: Decimal = Field(gt=0)
    objective_price: Decimal | None = Field(default=None, gt=0)
    reference_level_id: str | None = None
    atr14: Decimal | None = Field(default=None, ge=0)
    volatility_buffer_atr: Decimal | None = Field(default=None, ge=0)
    volatility_buffer_price: Decimal | None = Field(default=None, ge=0)
    buffered_stop_price: Decimal | None = Field(default=None, gt=0)
    risk_per_unit: Decimal | None = Field(default=None, gt=0)
    risk_pct: Decimal | None = Field(default=None, gt=0)
    risk_atr: Decimal | None = Field(default=None, gt=0)
    stop_distance_state: StopDistanceState
    reward_per_unit: Decimal | None = Field(default=None, gt=0)
    reward_to_risk: Decimal | None = Field(default=None, gt=0)
    reward_feasibility: RewardFeasibility
    position_size_denominator: Decimal | None = Field(default=None, gt=0)
    reason: str | None = None
    trade_authorization: Literal[False] = False


class VolatilityRiskReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = VOLATILITY_RISK_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeVolatilityRisk, ...]
    scenarios: tuple[ScenarioRiskAssessment, ...] = ()
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> VolatilityRiskReport:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("volatility report must contain M, W, D, 1H, and 15m in canonical order")
        ready = sum(item.status == DataStatus.READY for item in self.timeframes)
        expected = (
            SnapshotStatus.COMPLETE
            if ready == len(TIMEFRAME_ORDER)
            else SnapshotStatus.PARTIAL
            if ready
            else SnapshotStatus.UNAVAILABLE
        )
        if self.status != expected:
            raise ValueError(f"volatility report status must be {expected}")
        return self


def _percentile(values: list[float], quantile: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * quantile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _history_tier(size: int, config: VolatilityRiskConfig) -> VolatilityHistoryTier:
    if size >= config.deep_history:
        return VolatilityHistoryTier.DEEP
    if size >= config.standard_history:
        return VolatilityHistoryTier.STANDARD
    return VolatilityHistoryTier.MINIMAL


def _regime(percentile: float | None, config: VolatilityRiskConfig) -> VolatilityRegime:
    if percentile is None:
        return VolatilityRegime.HISTORY_LIMITED
    if percentile <= float(config.compressed_percentile_at):
        return VolatilityRegime.COMPRESSED
    if percentile < float(config.elevated_percentile_at):
        return VolatilityRegime.NORMAL
    if percentile < float(config.extreme_percentile_at):
        return VolatilityRegime.ELEVATED
    return VolatilityRegime.EXTREME


def _range_state(ratio: float, config: VolatilityRiskConfig) -> RangeState:
    if ratio < float(config.compressed_range_ratio):
        return RangeState.COMPRESSED
    if ratio <= float(config.expanded_range_ratio):
        return RangeState.NORMAL
    if ratio <= float(config.shock_range_ratio):
        return RangeState.EXPANDED
    return RangeState.SHOCK


def _gap_context(
    frame: TimeframeSnapshot,
    atr_series: list[float | None],
    config: VolatilityRiskConfig,
) -> GapRiskContext:
    candles = frame.confirmed_candles
    indices = list(range(1, len(candles)))[-config.gap_lookback :]
    if not indices:
        return GapRiskContext(
            observations=0,
            meaningful_gap_threshold_atr=config.meaningful_gap_atr,
        )
    signed_pct: list[float] = []
    absolute_pct: list[float] = []
    gap_atr: list[float] = []
    current_gap_atr = None
    for index in indices:
        previous, current = candles[index - 1], candles[index]
        gap = float(current.open - previous.close)
        pct = gap / float(previous.close) * 100.0
        signed_pct.append(pct)
        absolute_pct.append(abs(pct))
        item_atr = atr_series[index]
        if item_atr is not None and item_atr > 0:
            ratio = abs(gap) / item_atr
            gap_atr.append(ratio)
            if index == indices[-1]:
                current_gap_atr = ratio
    meaningful = sum(value >= float(config.meaningful_gap_atr) for value in gap_atr)
    return GapRiskContext(
        observations=len(indices),
        atr_comparable_observations=len(gap_atr),
        current_gap_pct=rounded(signed_pct[-1]),
        current_gap_atr=None if current_gap_atr is None else rounded(current_gap_atr),
        median_absolute_gap_pct=rounded(median(absolute_pct)),
        percentile_90_absolute_gap_pct=rounded(_percentile(absolute_pct, 0.90)),
        maximum_absolute_gap_pct=rounded(max(absolute_pct)),
        meaningful_gap_frequency_pct=(
            None if not gap_atr else rounded(meaningful / len(gap_atr) * 100.0)
        ),
        meaningful_gap_threshold_atr=config.meaningful_gap_atr,
    )


def _unavailable(
    frame: TimeframeSnapshot,
    config: VolatilityRiskConfig,
    reason: str,
    *,
    status: DataStatus = DataStatus.INSUFFICIENT_DATA,
) -> TimeframeVolatilityRisk:
    return TimeframeVolatilityRisk(
        timeframe=frame.timeframe,
        status=status,
        candles_used=len(frame.confirmed_candles),
        required_candles=config.atr_period,
        confirmed_through=frame.confirmed_through,
        gap_risk=GapRiskContext(
            observations=0,
            meaningful_gap_threshold_atr=config.meaningful_gap_atr,
        ),
        reason=reason,
    )


def analyze_timeframe_volatility_risk(
    frame: TimeframeSnapshot,
    config: VolatilityRiskConfig = DEFAULT_VOLATILITY_RISK_CONFIG,
) -> TimeframeVolatilityRisk:
    if frame.status != DataStatus.READY:
        return _unavailable(
            frame,
            config,
            frame.reason or f"source timeframe status is {frame.status}",
            status=frame.status,
        )
    candles = frame.confirmed_candles
    if len(candles) < config.atr_period:
        return _unavailable(
            frame,
            config,
            f"requires at least {config.atr_period} confirmed candles; received {len(candles)}",
        )
    ranges = true_ranges(candles)
    atr_series = wilder_average(ranges, config.atr_period)
    atr = atr_series[-1]
    if atr is None:
        return _unavailable(frame, config, "ATR warm-up is incomplete")
    close = float(candles[-1].close)
    atr_pct = 0.0 if close == 0 else atr / close * 100.0
    returns = [
        (float(current.close) / float(previous.close) - 1.0) * 100.0
        for previous, current in zip(candles, candles[1:])
    ][-config.realized_lookback :]
    realized = stdev(returns) if len(returns) >= 2 else 0.0
    prior_atr_percent = [
        value / float(candle.close) * 100.0
        for candle, value in zip(candles[:-1], atr_series[:-1])
        if value is not None
    ]
    flags: list[str] = []
    if len(prior_atr_percent) >= config.regime_minimum_samples:
        percentile = sum(value <= atr_pct for value in prior_atr_percent) / len(prior_atr_percent) * 100.0
    else:
        percentile = None
        flags.append("volatility_regime_history_limited")
    prior_ranges = ranges[:-1][-config.range_baseline :]
    baseline = median(prior_ranges) if prior_ranges else ranges[-1]
    range_ratio = 0.0 if atr == 0 else ranges[-1] / atr
    baseline_ratio = (
        1.0
        if baseline == 0 and ranges[-1] == 0
        else float("inf")
        if baseline == 0
        else ranges[-1] / baseline
    )
    developing = None
    if frame.developing_candle is not None:
        candle = frame.developing_candle
        previous_close = float(candles[-1].close)
        provisional_range = max(
            float(candle.high - candle.low),
            abs(float(candle.high) - previous_close),
            abs(float(candle.low) - previous_close),
        )
        gap_pct = (float(candle.open) / previous_close - 1.0) * 100.0
        developing = DevelopingVolatilityPulse(
            observed_at=candle.observed_at,
            completion_ratio=candle.completion_ratio,
            provisional_true_range=rounded(provisional_range),
            provisional_true_range_atr=None if atr == 0 else rounded(provisional_range / atr),
            provisional_gap_pct=rounded(gap_pct),
        )
    return TimeframeVolatilityRisk(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        candles_used=len(candles),
        required_candles=config.atr_period,
        confirmed_through=frame.confirmed_through,
        history_tier=_history_tier(len(candles), config),
        reference_price=candles[-1].close,
        atr14=rounded(atr),
        atr_percent=rounded(atr_pct),
        realized_volatility_per_bar_pct=rounded(realized),
        realized_observations=len(returns),
        volatility_regime=_regime(percentile, config),
        atr_percent_percentile=None if percentile is None else rounded(percentile),
        current_true_range=rounded(ranges[-1]),
        current_true_range_atr=rounded(range_ratio),
        range_state=_range_state(baseline_ratio, config),
        range_baseline_median=rounded(baseline),
        gap_risk=_gap_context(frame, atr_series, config),
        one_atr_price_distance=rounded(atr),
        structural_buffer_price=rounded(atr * float(config.structural_buffer_atr)),
        developing_pulse=developing,
        quality_flags=tuple(flags),
    )


def _stop_state(risk_atr: float, config: VolatilityRiskConfig) -> StopDistanceState:
    if risk_atr < float(config.minimum_stop_atr):
        return StopDistanceState.TOO_TIGHT_FOR_NORMAL_NOISE
    if risk_atr <= float(config.normal_stop_max_atr):
        return StopDistanceState.WITHIN_CONFIGURED_RANGE
    if risk_atr <= float(config.wide_stop_max_atr):
        return StopDistanceState.WIDE
    return StopDistanceState.EXTREME


def _reward_state(value: float | None) -> RewardFeasibility:
    if value is None:
        return RewardFeasibility.OBJECTIVE_NOT_SUPPLIED
    if value < 1:
        return RewardFeasibility.BELOW_ONE_R
    if value < 2:
        return RewardFeasibility.BETWEEN_ONE_AND_TWO_R
    return RewardFeasibility.AT_LEAST_TWO_R


def evaluate_risk_scenario(
    scenario: RiskScenario,
    timeframe: TimeframeVolatilityRisk,
    config: VolatilityRiskConfig = DEFAULT_VOLATILITY_RISK_CONFIG,
) -> ScenarioRiskAssessment:
    if (
        timeframe.status != DataStatus.READY
        or timeframe.atr14 is None
        or timeframe.atr14 <= 0
    ):
        return ScenarioRiskAssessment(
            scenario_id=scenario.scenario_id,
            timeframe=scenario.timeframe,
            direction=scenario.direction,
            status=DataStatus.INSUFFICIENT_DATA,
            entry_price=scenario.entry_price,
            structural_invalidation_price=scenario.structural_invalidation_price,
            objective_price=scenario.objective_price,
            reference_level_id=scenario.reference_level_id,
            stop_distance_state=StopDistanceState.UNAVAILABLE,
            reward_feasibility=RewardFeasibility.UNAVAILABLE,
            reason="positive confirmed ATR is unavailable for the scenario timeframe",
        )
    atr = float(timeframe.atr14)
    buffer_price = atr * float(config.structural_buffer_atr)
    invalidation = float(scenario.structural_invalidation_price)
    entry = float(scenario.entry_price)
    stop = invalidation - buffer_price if scenario.direction == RiskDirection.LONG else invalidation + buffer_price
    if stop <= 0:
        return ScenarioRiskAssessment(
            scenario_id=scenario.scenario_id,
            timeframe=scenario.timeframe,
            direction=scenario.direction,
            status=DataStatus.INVALID,
            entry_price=scenario.entry_price,
            structural_invalidation_price=scenario.structural_invalidation_price,
            objective_price=scenario.objective_price,
            reference_level_id=scenario.reference_level_id,
            atr14=timeframe.atr14,
            volatility_buffer_atr=config.structural_buffer_atr,
            volatility_buffer_price=rounded(buffer_price),
            stop_distance_state=StopDistanceState.UNAVAILABLE,
            reward_feasibility=RewardFeasibility.UNAVAILABLE,
            reason="volatility-buffered stop is not a positive price",
        )
    risk = abs(entry - stop)
    risk_atr = risk / atr
    risk_pct = risk / entry * 100.0
    reward = None if scenario.objective_price is None else abs(float(scenario.objective_price) - entry)
    reward_to_risk = None if reward is None else reward / risk
    return ScenarioRiskAssessment(
        scenario_id=scenario.scenario_id,
        timeframe=scenario.timeframe,
        direction=scenario.direction,
        status=DataStatus.READY,
        entry_price=scenario.entry_price,
        structural_invalidation_price=scenario.structural_invalidation_price,
        objective_price=scenario.objective_price,
        reference_level_id=scenario.reference_level_id,
        atr14=timeframe.atr14,
        volatility_buffer_atr=config.structural_buffer_atr,
        volatility_buffer_price=rounded(buffer_price),
        buffered_stop_price=rounded(stop),
        risk_per_unit=rounded(risk),
        risk_pct=rounded(risk_pct),
        risk_atr=rounded(risk_atr),
        stop_distance_state=_stop_state(risk_atr, config),
        reward_per_unit=None if reward is None else rounded(reward),
        reward_to_risk=None if reward_to_risk is None else rounded(reward_to_risk),
        reward_feasibility=_reward_state(reward_to_risk),
        position_size_denominator=rounded(risk),
    )


def analyze_volatility_risk(
    snapshot: CanonicalMarketSnapshot,
    scenarios: tuple[RiskScenario, ...] = (),
    config: VolatilityRiskConfig = DEFAULT_VOLATILITY_RISK_CONFIG,
) -> VolatilityRiskReport:
    identifiers = tuple(item.scenario_id for item in scenarios)
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("scenario IDs must be unique")
    timeframes = tuple(analyze_timeframe_volatility_risk(frame, config) for frame in snapshot.timeframes)
    by_timeframe = {item.timeframe: item for item in timeframes}
    scenario_results = tuple(
        evaluate_risk_scenario(item, by_timeframe[item.timeframe], config)
        for item in scenarios
    )
    ready = sum(item.status == DataStatus.READY for item in timeframes)
    status = (
        SnapshotStatus.COMPLETE
        if ready == len(TIMEFRAME_ORDER)
        else SnapshotStatus.PARTIAL
        if ready
        else SnapshotStatus.UNAVAILABLE
    )
    report_id = sha256(
        f"{VOLATILITY_RISK_ENGINE_VERSION}:{snapshot.snapshot_id}:"
        f"{','.join(item.model_dump_json() for item in scenarios)}:{config.model_dump_json()}".encode("utf-8")
    ).hexdigest()
    flags = [] if status == SnapshotStatus.COMPLETE else [f"timeframe_coverage:{ready}/{len(TIMEFRAME_ORDER)}"]
    return VolatilityRiskReport(
        report_id=report_id,
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        timeframes=timeframes,
        scenarios=scenario_results,
        quality_flags=tuple(flags),
    )
