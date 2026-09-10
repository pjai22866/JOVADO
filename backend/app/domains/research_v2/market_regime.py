from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from statistics import median
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import (
    CandleState,
    CanonicalMarketSnapshot,
    CompletionRatio,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    ProviderKind,
    SnapshotStatus,
    TIMEFRAME_ORDER,
    _is_aware,
)
from app.domains.research_v2.indicators import rounded, true_ranges, wilder_average
from app.domains.research_v2.market_structure import (
    MarketStructureReport,
    StructureState,
    analyze_market_structure,
)
from app.domains.research_v2.trend import (
    TrendHealthState,
    TrendPhase,
    TrendReport,
    TrendState,
    TrendStrength,
    analyze_trend,
)
from app.domains.research_v2.velocity import (
    PathQuality,
    VelocityChange,
    VelocityPace,
    VelocityReport,
    analyze_velocity,
)
from app.domains.research_v2.versions import MARKET_REGIME_ENGINE_VERSION


class MarketRegimeState(StrEnum):
    TRENDING_UP = "TRENDING_UP"
    TRENDING_DOWN = "TRENDING_DOWN"
    RANGE = "RANGE"
    TRANSITION = "TRANSITION"


class MarketDirectionalBias(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    MIXED = "MIXED"


class RealizedVolatilityState(StrEnum):
    QUIET = "QUIET"
    NORMAL = "NORMAL"
    EXPANDING = "EXPANDING"
    HIGH = "HIGH"


class VolatilityDirection(StrEnum):
    CONTRACTING = "CONTRACTING"
    STABLE = "STABLE"
    EXPANDING = "EXPANDING"


class ImpliedVolatilityState(StrEnum):
    DEPRESSED = "DEPRESSED"
    NORMAL = "NORMAL"
    ELEVATED = "ELEVATED"
    EXTREME = "EXTREME"


class BreadthDirection(StrEnum):
    BROADLY_POSITIVE = "BROADLY_POSITIVE"
    BALANCED = "BALANCED"
    BROADLY_NEGATIVE = "BROADLY_NEGATIVE"


class BreadthTrend(StrEnum):
    IMPROVING = "IMPROVING"
    STABLE = "STABLE"
    DETERIORATING = "DETERIORATING"
    UNAVAILABLE = "UNAVAILABLE"


class BreadthAlignment(StrEnum):
    CONFIRMING = "CONFIRMING"
    NEGATIVE_DIVERGENCE = "NEGATIVE_DIVERGENCE"
    POSITIVE_DIVERGENCE = "POSITIVE_DIVERGENCE"
    NEUTRAL = "NEUTRAL"
    UNAVAILABLE = "UNAVAILABLE"


class MarketAlignment(StrEnum):
    BULLISH_ALIGNED = "BULLISH_ALIGNED"
    BEARISH_ALIGNED = "BEARISH_ALIGNED"
    BULLISH_WITH_RANGE = "BULLISH_WITH_RANGE"
    BEARISH_WITH_RANGE = "BEARISH_WITH_RANGE"
    RANGE_DOMINANT = "RANGE_DOMINANT"
    MIXED = "MIXED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class MarketEnvironment(StrEnum):
    SUPPORTIVE = "SUPPORTIVE"
    DEFENSIVE = "DEFENSIVE"
    NEUTRAL = "NEUTRAL"
    MIXED = "MIXED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class MarketRegimeConfig(ContractModel):
    atr_period: int = Field(default=14, ge=2, le=100)
    volatility_baseline_bars: int = Field(default=20, ge=5, le=100)
    volatility_direction_bars: int = Field(default=5, ge=2, le=20)
    minimum_volatility_baseline: int = Field(default=5, ge=3, le=20)
    quiet_volatility_ratio: Decimal = Field(default=Decimal("0.75"), gt=0, lt=1)
    expanding_volatility_ratio: Decimal = Field(default=Decimal("1.25"), gt=1)
    high_volatility_ratio: Decimal = Field(default=Decimal("1.75"), gt=1)
    volatility_direction_boundary: Decimal = Field(default=Decimal("0.10"), ge=0, lt=1)
    adx_trendless_below: Decimal = Field(default=Decimal("20"), ge=0, le=100)
    adx_trending_at: Decimal = Field(default=Decimal("25"), ge=0, le=100)
    breadth_direction_boundary: Decimal = Field(default=Decimal("0.10"), ge=0, lt=1)
    breadth_trend_boundary: Decimal = Field(default=Decimal("0.05"), ge=0, lt=1)
    breadth_lookback: int = Field(default=5, ge=2, le=20)
    implied_baseline_bars: int = Field(default=20, ge=5, le=100)
    implied_direction_bars: int = Field(default=5, ge=2, le=20)
    implied_depressed_ratio: Decimal = Field(default=Decimal("0.75"), gt=0, lt=1)
    implied_elevated_ratio: Decimal = Field(default=Decimal("1.25"), gt=1)
    implied_extreme_ratio: Decimal = Field(default=Decimal("1.75"), gt=1)

    @model_validator(mode="after")
    def validate_boundaries(self) -> MarketRegimeConfig:
        if not self.quiet_volatility_ratio < 1 < self.expanding_volatility_ratio < self.high_volatility_ratio:
            raise ValueError("realized-volatility thresholds must be strictly ordered")
        if not self.implied_depressed_ratio < 1 < self.implied_elevated_ratio < self.implied_extreme_ratio:
            raise ValueError("implied-volatility thresholds must be strictly ordered")
        if self.adx_trending_at <= self.adx_trendless_below:
            raise ValueError("trending ADX threshold must exceed trendless threshold")
        if self.minimum_volatility_baseline > self.volatility_baseline_bars:
            raise ValueError("minimum volatility baseline cannot exceed full baseline")
        return self


DEFAULT_MARKET_REGIME_CONFIG = MarketRegimeConfig()


class BreadthObservation(ContractModel):
    timeframe: MarketTimeframe
    state: CandleState
    end_at: datetime
    observed_at: datetime
    advances: int = Field(ge=0)
    declines: int = Field(ge=0)
    unchanged: int = Field(ge=0)
    universe_count: int = Field(gt=0)
    new_52_week_highs: int | None = Field(default=None, ge=0)
    new_52_week_lows: int | None = Field(default=None, ge=0)
    above_20dma_pct: Decimal | None = Field(default=None, ge=0, le=100)
    above_50dma_pct: Decimal | None = Field(default=None, ge=0, le=100)
    above_200dma_pct: Decimal | None = Field(default=None, ge=0, le=100)
    completion_ratio: CompletionRatio | None = None

    @model_validator(mode="after")
    def validate_observation(self) -> BreadthObservation:
        if not _is_aware(self.end_at) or not _is_aware(self.observed_at):
            raise ValueError("breadth timestamps must include a timezone")
        if self.advances + self.declines + self.unchanged != self.universe_count:
            raise ValueError("breadth counts must exactly match universe_count")
        for value in (self.new_52_week_highs, self.new_52_week_lows):
            if value is not None and value > self.universe_count:
                raise ValueError("52-week breadth count cannot exceed universe_count")
        if self.state == CandleState.CONFIRMED:
            if self.observed_at < self.end_at:
                raise ValueError("confirmed breadth cannot be observed before period end")
            if self.completion_ratio != Decimal("1"):
                raise ValueError("confirmed breadth requires completion_ratio=1")
        elif self.completion_ratio is not None and not Decimal("0") <= self.completion_ratio < Decimal("1"):
            raise ValueError("developing breadth completion must be below 1")
        return self


class BreadthSeries(ContractModel):
    universe_id: str = Field(min_length=1, max_length=256)
    status: DataStatus
    provider: ProviderKind = ProviderKind.NSE
    retrieved_at: datetime
    observations: tuple[BreadthObservation, ...] = ()
    reason: str | None = None
    quality_flags: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_series(self) -> BreadthSeries:
        if not _is_aware(self.retrieved_at):
            raise ValueError("retrieved_at must include a timezone")
        ordering = tuple((item.observed_at, item.timeframe, item.state) for item in self.observations)
        if ordering != tuple(sorted(ordering)):
            raise ValueError("breadth observations must be sorted by observed_at")
        identities = tuple((item.timeframe, item.state, item.end_at) for item in self.observations)
        if len(identities) != len(set(identities)):
            raise ValueError("breadth observations must be unique per timeframe, state, and end_at")
        if self.status == DataStatus.READY:
            if not self.observations or self.reason is not None:
                raise ValueError("READY breadth requires observations and no reason")
        elif self.reason is None:
            raise ValueError("non-READY breadth requires a reason")
        return self


class MarketRegimeRequest(ContractModel):
    market_snapshot: CanonicalMarketSnapshot
    breadth: BreadthSeries | None = None
    india_vix_snapshot: CanonicalMarketSnapshot | None = None


class RealizedVolatilityAssessment(ContractModel):
    status: DataStatus
    atr_pct: Decimal | None = Field(default=None, ge=0)
    baseline_atr_pct: Decimal | None = Field(default=None, ge=0)
    ratio_to_baseline: Decimal | None = Field(default=None, ge=0)
    baseline_bars: int = Field(default=0, ge=0)
    state: RealizedVolatilityState | None = None
    direction: VolatilityDirection | None = None
    reason: str | None = None


class ImpliedVolatilityAssessment(ContractModel):
    status: DataStatus
    vix_symbol: str | None = None
    current: Decimal | None = Field(default=None, gt=0)
    baseline: Decimal | None = Field(default=None, gt=0)
    ratio_to_baseline: Decimal | None = Field(default=None, gt=0)
    baseline_bars: int = Field(default=0, ge=0)
    state: ImpliedVolatilityState | None = None
    direction: VolatilityDirection | None = None
    confirmed_through: datetime | None = None
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None


class DevelopingBreadthPulse(ContractModel):
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    advances: int = Field(ge=0)
    declines: int = Field(ge=0)
    net_share: Decimal = Field(ge=-1, le=1)
    direction: BreadthDirection
    decision_eligible: Literal[False] = False
    message: str = "Developing breadth is a live preview and cannot confirm a market regime."


class BreadthAssessment(ContractModel):
    status: DataStatus
    universe_id: str | None = None
    advances: int | None = Field(default=None, ge=0)
    declines: int | None = Field(default=None, ge=0)
    unchanged: int | None = Field(default=None, ge=0)
    advance_decline_ratio: Decimal | None = Field(default=None, ge=0)
    net_share: Decimal | None = Field(default=None, ge=-1, le=1)
    direction: BreadthDirection | None = None
    trend: BreadthTrend | None = None
    alignment: BreadthAlignment = BreadthAlignment.UNAVAILABLE
    new_52_week_highs: int | None = Field(default=None, ge=0)
    new_52_week_lows: int | None = Field(default=None, ge=0)
    above_20dma_pct: Decimal | None = Field(default=None, ge=0, le=100)
    above_50dma_pct: Decimal | None = Field(default=None, ge=0, le=100)
    above_200dma_pct: Decimal | None = Field(default=None, ge=0, le=100)
    confirmed_through: datetime | None = None
    developing_pulse: DevelopingBreadthPulse | None = None
    reason: str | None = None


class DevelopingRegimePulse(ContractModel):
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    trend_pressure: str
    displacement_from_confirmed_atr: Decimal
    decision_eligible: Literal[False] = False
    message: str = "Developing market candle is context only and cannot change the confirmed regime."


class TimeframeMarketRegime(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    confirmed_through: datetime | None = None
    regime: MarketRegimeState | None = None
    directional_bias: MarketDirectionalBias | None = None
    trend_state: TrendState | None = None
    trend_phase: TrendPhase | None = None
    trend_strength: TrendStrength | None = None
    trend_health: TrendHealthState | None = None
    adx14: Decimal | None = Field(default=None, ge=0, le=100)
    plus_di14: Decimal | None = Field(default=None, ge=0, le=100)
    minus_di14: Decimal | None = Field(default=None, ge=0, le=100)
    internal_structure: StructureState | None = None
    external_structure: StructureState | None = None
    velocity_pace: VelocityPace | None = None
    velocity_change: VelocityChange | None = None
    path_quality: PathQuality | None = None
    realized_volatility: RealizedVolatilityAssessment
    implied_volatility: ImpliedVolatilityAssessment
    breadth: BreadthAssessment
    developing_pulse: DevelopingRegimePulse | None = None
    evidence: tuple[str, ...] = ()
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False


class TopDownMarketContext(ContractModel):
    alignment: MarketAlignment
    environment: MarketEnvironment
    anchor_timeframe: MarketTimeframe | None = None
    higher_timeframes_used: tuple[MarketTimeframe, ...] = ()
    higher_timeframe_regimes: tuple[MarketRegimeState, ...] = ()
    daily_breadth_alignment: BreadthAlignment = BreadthAlignment.UNAVAILABLE
    daily_realized_volatility: RealizedVolatilityState | None = None
    daily_implied_volatility: ImpliedVolatilityState | None = None
    summary: str = Field(min_length=1, max_length=512)
    trade_authorization: Literal[False] = False


class MarketRegimeReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = MARKET_REGIME_ENGINE_VERSION
    market_snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    trend_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    structure_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    velocity_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    market_instrument_id: str = Field(min_length=1, max_length=256)
    market_symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeMarketRegime, ...]
    top_down: TopDownMarketContext
    breadth_universe_id: str | None = None
    india_vix_snapshot_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> MarketRegimeReport:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("market regime must use canonical timeframe order")
        return self


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _volatility_state(ratio: float, config: MarketRegimeConfig) -> RealizedVolatilityState:
    if ratio < float(config.quiet_volatility_ratio):
        return RealizedVolatilityState.QUIET
    if ratio < float(config.expanding_volatility_ratio):
        return RealizedVolatilityState.NORMAL
    if ratio < float(config.high_volatility_ratio):
        return RealizedVolatilityState.EXPANDING
    return RealizedVolatilityState.HIGH


def _volatility_direction(current: float, prior: float, boundary: float) -> VolatilityDirection:
    ratio = current / prior if prior > 0 else 1.0
    if ratio > 1.0 + boundary:
        return VolatilityDirection.EXPANDING
    if ratio < 1.0 - boundary:
        return VolatilityDirection.CONTRACTING
    return VolatilityDirection.STABLE


def _realized_volatility(frame, config: MarketRegimeConfig) -> RealizedVolatilityAssessment:
    if frame.status != DataStatus.READY:
        return RealizedVolatilityAssessment(status=frame.status, reason=frame.reason or "market timeframe unavailable")
    atrs = wilder_average(true_ranges(frame.confirmed_candles), config.atr_period)
    atr_percentages = [
        atr / float(candle.close) * 100
        for candle, atr in zip(frame.confirmed_candles, atrs)
        if atr is not None and candle.close > 0
    ]
    if len(atr_percentages) < config.minimum_volatility_baseline + 1:
        return RealizedVolatilityAssessment(
            status=DataStatus.INSUFFICIENT_DATA,
            reason=f"requires at least {config.minimum_volatility_baseline + 1} warmed ATR% observations",
        )
    baseline_bars = min(config.volatility_baseline_bars, len(atr_percentages) - 1)
    baseline = median(atr_percentages[-1 - baseline_bars : -1])
    current = atr_percentages[-1]
    ratio = current / baseline if baseline > 0 else 1.0
    prior_index = max(0, len(atr_percentages) - 1 - config.volatility_direction_bars)
    direction = _volatility_direction(
        current,
        atr_percentages[prior_index],
        float(config.volatility_direction_boundary),
    )
    return RealizedVolatilityAssessment(
        status=DataStatus.READY,
        atr_pct=rounded(current),
        baseline_atr_pct=rounded(baseline),
        ratio_to_baseline=rounded(ratio),
        baseline_bars=baseline_bars,
        state=_volatility_state(ratio, config),
        direction=direction,
    )


def _implied_volatility(
    market_frame,
    india_vix_snapshot: CanonicalMarketSnapshot | None,
    config: MarketRegimeConfig,
) -> ImpliedVolatilityAssessment:
    if india_vix_snapshot is None:
        return ImpliedVolatilityAssessment(status=DataStatus.UNAVAILABLE, reason="India VIX snapshot was not supplied")
    vix_frame = india_vix_snapshot.timeframes[TIMEFRAME_ORDER.index(market_frame.timeframe)]
    if vix_frame.status != DataStatus.READY:
        return ImpliedVolatilityAssessment(status=vix_frame.status, vix_symbol=india_vix_snapshot.instrument.trading_symbol, reason=vix_frame.reason or "India VIX timeframe unavailable")
    market_ends = {item.end_at for item in market_frame.confirmed_candles}
    aligned = [item for item in vix_frame.confirmed_candles if item.end_at in market_ends]
    if not aligned or aligned[-1].end_at != market_frame.confirmed_through:
        return ImpliedVolatilityAssessment(
            status=DataStatus.INSUFFICIENT_DATA,
            vix_symbol=india_vix_snapshot.instrument.trading_symbol,
            reason="India VIX has no exact observation for the latest confirmed market period",
            quality_flags=(f"aligned_vix_candles:{len(aligned)}",),
        )
    if len(aligned) < config.implied_baseline_bars + 1:
        return ImpliedVolatilityAssessment(
            status=DataStatus.INSUFFICIENT_DATA,
            vix_symbol=india_vix_snapshot.instrument.trading_symbol,
            confirmed_through=aligned[-1].end_at,
            reason=f"requires {config.implied_baseline_bars + 1} aligned India VIX candles",
        )
    values = [float(item.close) for item in aligned]
    baseline = median(values[-1 - config.implied_baseline_bars : -1])
    current = values[-1]
    ratio = current / baseline
    if ratio < float(config.implied_depressed_ratio):
        state = ImpliedVolatilityState.DEPRESSED
    elif ratio < float(config.implied_elevated_ratio):
        state = ImpliedVolatilityState.NORMAL
    elif ratio < float(config.implied_extreme_ratio):
        state = ImpliedVolatilityState.ELEVATED
    else:
        state = ImpliedVolatilityState.EXTREME
    prior = values[-1 - config.implied_direction_bars]
    return ImpliedVolatilityAssessment(
        status=DataStatus.READY,
        vix_symbol=india_vix_snapshot.instrument.trading_symbol,
        current=aligned[-1].close,
        baseline=rounded(baseline),
        ratio_to_baseline=rounded(ratio),
        baseline_bars=config.implied_baseline_bars,
        state=state,
        direction=_volatility_direction(current, prior, float(config.volatility_direction_boundary)),
        confirmed_through=aligned[-1].end_at,
    )


def _breadth_direction(net_share: float, config: MarketRegimeConfig) -> BreadthDirection:
    boundary = float(config.breadth_direction_boundary)
    if net_share > boundary:
        return BreadthDirection.BROADLY_POSITIVE
    if net_share < -boundary:
        return BreadthDirection.BROADLY_NEGATIVE
    return BreadthDirection.BALANCED


def _breadth_alignment(regime: MarketRegimeState, direction: BreadthDirection) -> BreadthAlignment:
    if regime == MarketRegimeState.TRENDING_UP:
        if direction == BreadthDirection.BROADLY_POSITIVE:
            return BreadthAlignment.CONFIRMING
        if direction == BreadthDirection.BROADLY_NEGATIVE:
            return BreadthAlignment.NEGATIVE_DIVERGENCE
    if regime == MarketRegimeState.TRENDING_DOWN:
        if direction == BreadthDirection.BROADLY_NEGATIVE:
            return BreadthAlignment.CONFIRMING
        if direction == BreadthDirection.BROADLY_POSITIVE:
            return BreadthAlignment.POSITIVE_DIVERGENCE
    return BreadthAlignment.NEUTRAL


def _breadth_assessment(
    timeframe: MarketTimeframe,
    market_frame,
    regime: MarketRegimeState,
    breadth: BreadthSeries | None,
    config: MarketRegimeConfig,
) -> BreadthAssessment:
    if breadth is None:
        return BreadthAssessment(status=DataStatus.UNAVAILABLE, reason="breadth series was not supplied")
    if breadth.status != DataStatus.READY:
        return BreadthAssessment(status=breadth.status, universe_id=breadth.universe_id, reason=breadth.reason or "breadth unavailable")
    confirmed = [
        item
        for item in breadth.observations
        if item.timeframe == timeframe and item.state == CandleState.CONFIRMED
    ]
    exact = next((item for item in reversed(confirmed) if item.end_at == market_frame.confirmed_through), None)
    developing = next(
        (
            item
            for item in reversed(breadth.observations)
            if item.timeframe == timeframe
            and item.state == CandleState.DEVELOPING
            and market_frame.developing_candle is not None
            and item.end_at == market_frame.developing_candle.end_at
        ),
        None,
    )
    developing_pulse = None
    if developing is not None:
        active = developing.advances + developing.declines
        net = 0.0 if active == 0 else (developing.advances - developing.declines) / active
        developing_pulse = DevelopingBreadthPulse(
            observed_at=developing.observed_at,
            completion_ratio=developing.completion_ratio,
            advances=developing.advances,
            declines=developing.declines,
            net_share=rounded(net),
            direction=_breadth_direction(net, config),
        )
    if exact is None:
        return BreadthAssessment(
            status=DataStatus.INSUFFICIENT_DATA,
            universe_id=breadth.universe_id,
            developing_pulse=developing_pulse,
            reason="no exact confirmed breadth observation for the market period",
        )
    active = exact.advances + exact.declines
    net_share = 0.0 if active == 0 else (exact.advances - exact.declines) / active
    ratio = float(exact.advances) / exact.declines if exact.declines > 0 else float(exact.advances)
    direction = _breadth_direction(net_share, config)
    aligned_history = sorted(
        (item for item in confirmed if item.end_at <= exact.end_at),
        key=lambda item: item.end_at,
    )
    trend = BreadthTrend.UNAVAILABLE
    if len(aligned_history) >= config.breadth_lookback:
        window = aligned_history[-config.breadth_lookback :]
        shares = []
        for item in window:
            count = item.advances + item.declines
            shares.append(0.0 if count == 0 else (item.advances - item.declines) / count)
        change = shares[-1] - shares[0]
        boundary = float(config.breadth_trend_boundary)
        trend = BreadthTrend.IMPROVING if change > boundary else BreadthTrend.DETERIORATING if change < -boundary else BreadthTrend.STABLE
    return BreadthAssessment(
        status=DataStatus.READY,
        universe_id=breadth.universe_id,
        advances=exact.advances,
        declines=exact.declines,
        unchanged=exact.unchanged,
        advance_decline_ratio=rounded(ratio),
        net_share=rounded(net_share),
        direction=direction,
        trend=trend,
        alignment=_breadth_alignment(regime, direction),
        new_52_week_highs=exact.new_52_week_highs,
        new_52_week_lows=exact.new_52_week_lows,
        above_20dma_pct=exact.above_20dma_pct,
        above_50dma_pct=exact.above_50dma_pct,
        above_200dma_pct=exact.above_200dma_pct,
        confirmed_through=exact.end_at,
        developing_pulse=developing_pulse,
    )


def _regime_state(
    trend,
    structure,
    config: MarketRegimeConfig,
) -> tuple[MarketRegimeState, MarketDirectionalBias, list[str]]:
    assert trend.metrics is not None
    adx = trend.metrics.adx14
    evidence: list[str] = [f"confirmed ADX(14)={adx}", f"trend state={trend.state.value}"]
    bullish = trend.state in {TrendState.BULLISH, TrendState.PROVISIONAL_BULLISH}
    bearish = trend.state in {TrendState.BEARISH, TrendState.PROVISIONAL_BEARISH}
    external_state = structure.external.state if structure.external is not None else None
    if external_state is not None:
        evidence.append(f"external structure={external_state.value}")
    if (bullish and external_state == StructureState.BEARISH) or (
        bearish and external_state == StructureState.BULLISH
    ):
        evidence.append("trend and confirmed external structure disagree")
        return MarketRegimeState.TRANSITION, MarketDirectionalBias.MIXED, evidence
    if trend.state == TrendState.SIDEWAYS or adx < config.adx_trendless_below:
        return MarketRegimeState.RANGE, MarketDirectionalBias.BULLISH if bullish else MarketDirectionalBias.BEARISH if bearish else MarketDirectionalBias.NEUTRAL, evidence
    if adx >= config.adx_trending_at and bullish:
        return MarketRegimeState.TRENDING_UP, MarketDirectionalBias.BULLISH, evidence
    if adx >= config.adx_trending_at and bearish:
        return MarketRegimeState.TRENDING_DOWN, MarketDirectionalBias.BEARISH, evidence
    return MarketRegimeState.TRANSITION, MarketDirectionalBias.BULLISH if bullish else MarketDirectionalBias.BEARISH if bearish else MarketDirectionalBias.MIXED, evidence


def _top_down(timeframes: tuple[TimeframeMarketRegime, ...]) -> TopDownMarketContext:
    by_timeframe = {item.timeframe: item for item in timeframes}
    higher = [by_timeframe[item] for item in (MarketTimeframe.MONTHLY, MarketTimeframe.WEEKLY, MarketTimeframe.DAILY) if by_timeframe[item].status == DataStatus.READY]
    if not higher:
        return TopDownMarketContext(alignment=MarketAlignment.INSUFFICIENT_DATA, environment=MarketEnvironment.INSUFFICIENT_DATA, summary="No confirmed Monthly, Weekly, or Daily regime is available.")
    states = [item.regime for item in higher]
    up = sum(item == MarketRegimeState.TRENDING_UP for item in states)
    down = sum(item == MarketRegimeState.TRENDING_DOWN for item in states)
    ranged = sum(item == MarketRegimeState.RANGE for item in states)
    if up == len(states):
        alignment = MarketAlignment.BULLISH_ALIGNED
        environment = MarketEnvironment.SUPPORTIVE
    elif up and not down and up + ranged == len(states):
        alignment = MarketAlignment.BULLISH_WITH_RANGE
        environment = MarketEnvironment.SUPPORTIVE
    elif down == len(states):
        alignment = MarketAlignment.BEARISH_ALIGNED
        environment = MarketEnvironment.DEFENSIVE
    elif down and not up and down + ranged == len(states):
        alignment = MarketAlignment.BEARISH_WITH_RANGE
        environment = MarketEnvironment.DEFENSIVE
    elif ranged == len(states):
        alignment = MarketAlignment.RANGE_DOMINANT
        environment = MarketEnvironment.NEUTRAL
    else:
        alignment = MarketAlignment.MIXED
        environment = MarketEnvironment.MIXED
    daily = by_timeframe[MarketTimeframe.DAILY]
    breadth_alignment = daily.breadth.alignment if daily.status == DataStatus.READY else BreadthAlignment.UNAVAILABLE
    realized = daily.realized_volatility.state if daily.realized_volatility.status == DataStatus.READY else None
    implied = daily.implied_volatility.state if daily.implied_volatility.status == DataStatus.READY else None
    if environment == MarketEnvironment.SUPPORTIVE and breadth_alignment == BreadthAlignment.NEGATIVE_DIVERGENCE:
        environment = MarketEnvironment.MIXED
    if environment == MarketEnvironment.DEFENSIVE and breadth_alignment == BreadthAlignment.POSITIVE_DIVERGENCE:
        environment = MarketEnvironment.MIXED
    if realized == RealizedVolatilityState.HIGH or implied == ImpliedVolatilityState.EXTREME:
        environment = MarketEnvironment.MIXED if environment == MarketEnvironment.SUPPORTIVE else environment
    anchor = MarketTimeframe.DAILY if daily.status == DataStatus.READY else higher[-1].timeframe
    summary = f"{alignment.value}; confirmed HTF regimes: " + ", ".join(f"{item.timeframe.value}={item.regime.value}" for item in higher)
    return TopDownMarketContext(
        alignment=alignment,
        environment=environment,
        anchor_timeframe=anchor,
        higher_timeframes_used=tuple(item.timeframe for item in higher),
        higher_timeframe_regimes=tuple(item.regime for item in higher if item.regime is not None),
        daily_breadth_alignment=breadth_alignment,
        daily_realized_volatility=realized,
        daily_implied_volatility=implied,
        summary=summary,
    )


def analyze_market_regime(
    market_snapshot: CanonicalMarketSnapshot,
    breadth: BreadthSeries | None = None,
    india_vix_snapshot: CanonicalMarketSnapshot | None = None,
    config: MarketRegimeConfig = DEFAULT_MARKET_REGIME_CONFIG,
    trend_report: TrendReport | None = None,
    structure_report: MarketStructureReport | None = None,
    velocity_report: VelocityReport | None = None,
) -> MarketRegimeReport:
    if india_vix_snapshot is not None:
        if india_vix_snapshot.instrument.instrument_id == market_snapshot.instrument.instrument_id:
            raise ValueError("India VIX snapshot cannot be the market price snapshot")
        if india_vix_snapshot.market_timezone != market_snapshot.market_timezone:
            raise ValueError("market and India VIX timezones must match")
    trend_report = trend_report or analyze_trend(market_snapshot)
    structure_report = structure_report or analyze_market_structure(market_snapshot)
    velocity_report = velocity_report or analyze_velocity(market_snapshot)
    for report_name, report in (("trend", trend_report), ("structure", structure_report), ("velocity", velocity_report)):
        if report.snapshot_id != market_snapshot.snapshot_id:
            raise ValueError(f"{report_name} report must belong to the supplied market snapshot")
    timeframes: list[TimeframeMarketRegime] = []
    for index, frame in enumerate(market_snapshot.timeframes):
        trend = trend_report.timeframes[index]
        structure = structure_report.timeframes[index]
        velocity = velocity_report.timeframes[index]
        realized = _realized_volatility(frame, config)
        implied = _implied_volatility(frame, india_vix_snapshot, config)
        if trend.status != DataStatus.READY:
            breadth_assessment = BreadthAssessment(status=DataStatus.UNAVAILABLE, reason="regime unavailable before confirmed trend")
            timeframes.append(
                TimeframeMarketRegime(
                    timeframe=frame.timeframe,
                    status=trend.status,
                    confirmed_through=frame.confirmed_through,
                    realized_volatility=realized,
                    implied_volatility=implied,
                    breadth=breadth_assessment,
                    reason=trend.reason or "confirmed trend unavailable",
                    quality_flags=("regime_requires_confirmed_trend",),
                )
            )
            continue
        regime, bias, evidence = _regime_state(trend, structure, config)
        breadth_assessment = _breadth_assessment(frame.timeframe, frame, regime, breadth, config)
        developing = None
        if trend.developing_pulse is not None and velocity.developing_pulse is not None:
            developing = DevelopingRegimePulse(
                observed_at=max(trend.developing_pulse.observed_at, velocity.developing_pulse.observed_at),
                completion_ratio=trend.developing_pulse.completion_ratio,
                trend_pressure=trend.developing_pulse.pressure.value,
                displacement_from_confirmed_atr=velocity.developing_pulse.displacement_from_confirmed_atr,
            )
        flags: list[str] = []
        if structure.status != DataStatus.READY:
            flags.append("market_structure_unavailable")
        if velocity.status != DataStatus.READY:
            flags.append("velocity_unavailable")
        if breadth_assessment.status != DataStatus.READY:
            flags.append(f"breadth:{breadth_assessment.status.value.lower()}")
        if implied.status != DataStatus.READY:
            flags.append(f"india_vix:{implied.status.value.lower()}")
        timeframes.append(
            TimeframeMarketRegime(
                timeframe=frame.timeframe,
                status=DataStatus.READY,
                confirmed_through=trend.confirmed_through,
                regime=regime,
                directional_bias=bias,
                trend_state=trend.state,
                trend_phase=trend.phase,
                trend_strength=trend.strength,
                trend_health=trend.health.state if trend.health is not None else None,
                adx14=trend.metrics.adx14 if trend.metrics is not None else None,
                plus_di14=trend.metrics.plus_di14 if trend.metrics is not None else None,
                minus_di14=trend.metrics.minus_di14 if trend.metrics is not None else None,
                internal_structure=structure.internal.state if structure.internal is not None else None,
                external_structure=structure.external.state if structure.external is not None else None,
                velocity_pace=velocity.pace,
                velocity_change=velocity.change,
                path_quality=velocity.path_quality,
                realized_volatility=realized,
                implied_volatility=implied,
                breadth=breadth_assessment,
                developing_pulse=developing,
                evidence=tuple(evidence),
                quality_flags=tuple(flags),
            )
        )
    timeframe_tuple = tuple(timeframes)
    ready = sum(item.status == DataStatus.READY for item in timeframe_tuple)
    status = SnapshotStatus.COMPLETE if ready == len(TIMEFRAME_ORDER) else SnapshotStatus.PARTIAL if ready else SnapshotStatus.UNAVAILABLE
    flags: list[str] = []
    if breadth is None:
        flags.append("breadth:unavailable")
    if india_vix_snapshot is None:
        flags.append("india_vix:unavailable")
    if status != SnapshotStatus.COMPLETE:
        flags.append(f"regime_timeframe_coverage:{ready}/{len(TIMEFRAME_ORDER)}")
    breadth_identity = "no-breadth" if breadth is None else _stable_id(breadth.model_dump_json())
    vix_identity = "no-vix" if india_vix_snapshot is None else india_vix_snapshot.snapshot_id
    return MarketRegimeReport(
        report_id=_stable_id(
            MARKET_REGIME_ENGINE_VERSION,
            market_snapshot.snapshot_id,
            trend_report.report_id,
            structure_report.report_id,
            velocity_report.report_id,
            breadth_identity,
            vix_identity,
        ),
        market_snapshot_id=market_snapshot.snapshot_id,
        trend_report_id=trend_report.report_id,
        structure_report_id=structure_report.report_id,
        velocity_report_id=velocity_report.report_id,
        market_instrument_id=market_snapshot.instrument.instrument_id,
        market_symbol=market_snapshot.instrument.trading_symbol,
        as_of=market_snapshot.as_of,
        status=status,
        timeframes=timeframe_tuple,
        top_down=_top_down(timeframe_tuple),
        breadth_universe_id=breadth.universe_id if breadth is not None else None,
        india_vix_snapshot_id=india_vix_snapshot.snapshot_id if india_vix_snapshot is not None else None,
        quality_flags=tuple(flags),
    )
