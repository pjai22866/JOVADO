from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import (
    CanonicalCandle,
    CanonicalMarketSnapshot,
    CompletionRatio,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    SnapshotStatus,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.versions import TREND_ENGINE_VERSION


class TrendState(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    PROVISIONAL_BULLISH = "PROVISIONAL_BULLISH"
    PROVISIONAL_BEARISH = "PROVISIONAL_BEARISH"
    SIDEWAYS = "SIDEWAYS"
    TRANSITION = "TRANSITION"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class TrendPhase(StrEnum):
    IMPULSE = "IMPULSE"
    PULLBACK = "PULLBACK"
    CONSOLIDATION = "CONSOLIDATION"
    EMERGING = "EMERGING"
    REVERSAL_RISK = "REVERSAL_RISK"
    UNDETERMINED = "UNDETERMINED"


class TrendStrength(StrEnum):
    NO_TREND = "NO_TREND"
    DEVELOPING = "DEVELOPING"
    ESTABLISHED = "ESTABLISHED"
    UNAVAILABLE = "UNAVAILABLE"


class TrendHealthState(StrEnum):
    HEALTHY = "HEALTHY"
    HEALTHY_PULLBACK = "HEALTHY_PULLBACK"
    EXTENDED = "EXTENDED"
    WEAKENING = "WEAKENING"
    EXHAUSTED = "EXHAUSTED"
    REVERSAL_RISK = "REVERSAL_RISK"
    DEVELOPING = "DEVELOPING"
    NO_TREND = "NO_TREND"
    MIXED = "MIXED"


class HistoryTier(StrEnum):
    INSUFFICIENT = "INSUFFICIENT"
    EARLY = "EARLY"
    STANDARD = "STANDARD"
    LONG_HISTORY = "LONG_HISTORY"


class TrendBias(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    MIXED = "MIXED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class BiasScope(StrEnum):
    FULL_HTF = "FULL_HTF"
    WEEKLY_LED = "WEEKLY_LED"
    DAILY_LED = "DAILY_LED"
    INTRADAY_ONLY = "INTRADAY_ONLY"
    NONE = "NONE"


class TrendContext(StrEnum):
    HTF_BULLISH_ALIGNED = "HTF_BULLISH_ALIGNED"
    HTF_BEARISH_ALIGNED = "HTF_BEARISH_ALIGNED"
    HTF_BULLISH_LOWER_PULLBACK = "HTF_BULLISH_LOWER_PULLBACK"
    HTF_BEARISH_LOWER_RALLY = "HTF_BEARISH_LOWER_RALLY"
    RANGE = "RANGE"
    MIXED = "MIXED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class EvidenceDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class DevelopingPressure(StrEnum):
    UP = "UP"
    DOWN = "DOWN"
    FLAT = "FLAT"


class PriceRelation(StrEnum):
    ABOVE = "ABOVE"
    BELOW = "BELOW"
    AT = "AT"


class TrendConfig(ContractModel):
    ema_fast_period: int = Field(default=20, ge=2)
    ema_slow_period: int = Field(default=50, ge=3)
    ema_long_period: int = Field(default=200, ge=20)
    adx_period: int = Field(default=14, ge=2)
    momentum_lookback: int = Field(default=20, ge=2)
    slope_lookback: int = Field(default=5, ge=1)
    persistence_lookback: int = Field(default=20, ge=2)
    minimum_history: int = Field(default=28, ge=20)
    standard_history: int = Field(default=55, ge=30)
    long_history: int = Field(default=200, ge=50)
    adx_trendless_below: Decimal = Field(default=Decimal("20"), ge=0, le=100)
    adx_established_at: Decimal = Field(default=Decimal("25"), ge=0, le=100)
    developing_pressure_atr: Decimal = Field(default=Decimal("0.25"), gt=0)
    extension_atr: Decimal = Field(default=Decimal("2.50"), gt=0)
    adx_deterioration: Decimal = Field(default=Decimal("2.00"), gt=0)
    di_spread_deterioration: Decimal = Field(default=Decimal("3.00"), gt=0)
    ema_separation_deterioration_atr: Decimal = Field(default=Decimal("0.15"), gt=0)
    momentum_deterioration_atr: Decimal = Field(default=Decimal("0.75"), gt=0)

    @model_validator(mode="after")
    def validate_config(self) -> TrendConfig:
        if self.ema_slow_period <= self.ema_fast_period:
            raise ValueError("slow EMA period must exceed fast EMA period")
        if self.ema_long_period <= self.ema_slow_period:
            raise ValueError("long EMA period must exceed slow EMA period")
        if self.adx_established_at <= self.adx_trendless_below:
            raise ValueError("established ADX threshold must exceed trendless threshold")
        minimum_required = max(
            self.ema_fast_period + self.slope_lookback,
            self.adx_period * 2,
            self.momentum_lookback + 1,
        )
        standard_required = max(
            self.ema_slow_period + self.slope_lookback,
            self.ema_fast_period + self.persistence_lookback - 1,
        )
        if self.minimum_history < minimum_required:
            raise ValueError(f"minimum_history must be at least {minimum_required}")
        if self.standard_history < standard_required:
            raise ValueError(f"standard_history must be at least {standard_required}")
        if self.standard_history <= self.minimum_history:
            raise ValueError("standard_history must exceed minimum_history")
        if self.long_history < self.ema_long_period:
            raise ValueError("long_history must cover the long EMA period")
        if self.long_history <= self.standard_history:
            raise ValueError("long_history must exceed standard_history")
        return self


DEFAULT_TREND_CONFIG = TrendConfig()


class TrendMetrics(ContractModel):
    close: Decimal
    ema20: Decimal
    ema50: Decimal | None = None
    ema200: Decimal | None = None
    atr14: Decimal
    atr_pct: Decimal
    ema20_slope_atr: Decimal
    ema50_slope_atr: Decimal | None = None
    adx14: Decimal
    plus_di14: Decimal
    minus_di14: Decimal
    momentum_20_atr: Decimal
    above_ema20_ratio: Decimal | None = Field(default=None, ge=0, le=1)


class TrendEvidence(ContractModel):
    factor: str = Field(min_length=1, max_length=64)
    direction: EvidenceDirection
    summary: str = Field(min_length=1, max_length=256)


class TrendHealthMetrics(ContractModel):
    adx_change: Decimal | None = None
    aligned_di_spread: Decimal
    aligned_di_spread_change: Decimal | None = None
    aligned_ema_separation_atr: Decimal | None = None
    aligned_ema_separation_change_atr: Decimal | None = None
    aligned_momentum_atr: Decimal
    aligned_momentum_change_atr: Decimal | None = None
    extension_from_ema20_atr: Decimal


class TrendHealthAssessment(ContractModel):
    state: TrendHealthState
    trajectory_bars: int = Field(ge=1)
    metrics: TrendHealthMetrics
    deterioration_signals: tuple[str, ...] = ()
    summary: str = Field(min_length=1, max_length=512)
    trade_authorization: Literal[False] = False


class DevelopingTrendPulse(ContractModel):
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    close: Decimal
    change_from_confirmed_pct: Decimal
    displacement_atr: Decimal
    relation_to_confirmed_ema20: PriceRelation
    pressure: DevelopingPressure
    decision_eligible: Literal[False] = False
    message: str = "Developing candle is context only; it cannot change the confirmed trend."


class TimeframeTrendAssessment(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    candles_used: int = Field(ge=0)
    required_candles: int = Field(ge=1)
    history_tier: HistoryTier
    confirmed_through: datetime | None = None
    state: TrendState
    phase: TrendPhase
    strength: TrendStrength
    metrics: TrendMetrics | None = None
    evidence: tuple[TrendEvidence, ...] = ()
    health: TrendHealthAssessment | None = None
    developing_pulse: DevelopingTrendPulse | None = None
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None

    @model_validator(mode="after")
    def validate_assessment(self) -> TimeframeTrendAssessment:
        if self.status == DataStatus.READY:
            if (
                self.metrics is None
                or self.health is None
                or self.confirmed_through is None
                or not self.evidence
            ):
                raise ValueError(
                    "READY trend assessment requires metrics, health, evidence, "
                    "and confirmed_through"
                )
            if self.state == TrendState.INSUFFICIENT_DATA:
                raise ValueError("READY trend assessment cannot be INSUFFICIENT_DATA")
            if self.reason is not None:
                raise ValueError("READY trend assessment cannot carry an unavailable reason")
            if self.history_tier == HistoryTier.INSUFFICIENT:
                raise ValueError("READY trend assessment cannot have insufficient history tier")
        else:
            if self.state != TrendState.INSUFFICIENT_DATA:
                raise ValueError("non-READY assessment must be INSUFFICIENT_DATA")
            if self.metrics is not None or self.health is not None or self.evidence:
                raise ValueError(
                    "non-READY assessment cannot expose computed trend evidence or health"
                )
            if self.reason is None:
                raise ValueError("non-READY assessment requires a reason")
            if self.history_tier != HistoryTier.INSUFFICIENT:
                raise ValueError("non-READY assessment must have insufficient history tier")
        return self


class MultiTimeframeTrend(ContractModel):
    bias: TrendBias
    bias_scope: BiasScope
    anchor_timeframe: MarketTimeframe | None = None
    confirmation_timeframe: MarketTimeframe | None = None
    context: TrendContext
    available_timeframes: tuple[MarketTimeframe, ...]
    missing_timeframes: tuple[MarketTimeframe, ...]
    higher_timeframe_alignment: str = Field(min_length=1, max_length=64)
    summary: str = Field(min_length=1, max_length=512)
    trade_authorization: Literal[False] = False


class TrendReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = TREND_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeTrendAssessment, ...]
    multi_timeframe: MultiTimeframeTrend
    quality_flags: tuple[str, ...] = ()
    limitations: tuple[str, ...] = (
        "Trend is descriptive context, not an entry or order recommendation.",
        "Support/resistance, market structure, volume, liquidity, and risk are "
        "evaluated by separate engines.",
    )

    @model_validator(mode="after")
    def validate_report(self) -> TrendReport:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("trend report must contain M, W, D, 1H, and 15m in canonical order")
        ready_count = sum(item.status == DataStatus.READY for item in self.timeframes)
        expected = (
            SnapshotStatus.COMPLETE
            if ready_count == len(TIMEFRAME_ORDER)
            else SnapshotStatus.PARTIAL
            if ready_count
            else SnapshotStatus.UNAVAILABLE
        )
        if self.status != expected:
            raise ValueError(f"trend report status must be {expected}")
        return self


def _rounded(value: float, places: str = "0.0001") -> Decimal:
    return Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _ema(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    seed = sum(values[:period]) / period
    result[period - 1] = seed
    alpha = 2.0 / (period + 1.0)
    current = seed
    for index in range(period, len(values)):
        current = (values[index] * alpha) + (current * (1.0 - alpha))
        result[index] = current
    return result


def _true_ranges(candles: tuple[CanonicalCandle, ...]) -> list[float]:
    ranges = [float(candles[0].high - candles[0].low)]
    for previous, current in zip(candles, candles[1:]):
        high = float(current.high)
        low = float(current.low)
        previous_close = float(previous.close)
        ranges.append(max(high - low, abs(high - previous_close), abs(low - previous_close)))
    return ranges


def _wilder_average(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    current = sum(values[:period]) / period
    result[period - 1] = current
    for index in range(period, len(values)):
        current = ((current * (period - 1)) + values[index]) / period
        result[index] = current
    return result


def _latest_dmi(candles: tuple[CanonicalCandle, ...], period: int) -> tuple[float, float, float]:
    true_ranges: list[float] = []
    plus_moves: list[float] = []
    minus_moves: list[float] = []
    for previous, current in zip(candles, candles[1:]):
        current_high = float(current.high)
        current_low = float(current.low)
        previous_high = float(previous.high)
        previous_low = float(previous.low)
        previous_close = float(previous.close)
        upward = current_high - previous_high
        downward = previous_low - current_low
        plus_moves.append(upward if upward > downward and upward > 0 else 0.0)
        minus_moves.append(downward if downward > upward and downward > 0 else 0.0)
        true_ranges.append(
            max(
                current_high - current_low,
                abs(current_high - previous_close),
                abs(current_low - previous_close),
            )
        )

    if len(true_ranges) < period:
        return 0.0, 0.0, 0.0

    smoothed_tr = sum(true_ranges[:period])
    smoothed_plus = sum(plus_moves[:period])
    smoothed_minus = sum(minus_moves[:period])
    dx_values: list[float] = []
    latest_plus_di = 0.0
    latest_minus_di = 0.0

    for index in range(period - 1, len(true_ranges)):
        if index >= period:
            smoothed_tr = smoothed_tr - (smoothed_tr / period) + true_ranges[index]
            smoothed_plus = smoothed_plus - (smoothed_plus / period) + plus_moves[index]
            smoothed_minus = smoothed_minus - (smoothed_minus / period) + minus_moves[index]
        if smoothed_tr <= 0:
            latest_plus_di = latest_minus_di = 0.0
        else:
            latest_plus_di = 100.0 * smoothed_plus / smoothed_tr
            latest_minus_di = 100.0 * smoothed_minus / smoothed_tr
        denominator = latest_plus_di + latest_minus_di
        dx_values.append(
            0.0
            if denominator == 0
            else 100.0 * abs(latest_plus_di - latest_minus_di) / denominator
        )

    if len(dx_values) < period:
        return 0.0, latest_plus_di, latest_minus_di
    adx = sum(dx_values[:period]) / period
    for value in dx_values[period:]:
        adx = ((adx * (period - 1)) + value) / period
    return adx, latest_plus_di, latest_minus_di


def _evidence(factor: str, observed_direction: float, summary: str) -> TrendEvidence:
    direction = (
        EvidenceDirection.BULLISH
        if observed_direction > 0
        else EvidenceDirection.BEARISH
        if observed_direction < 0
        else EvidenceDirection.NEUTRAL
    )
    return TrendEvidence(
        factor=factor,
        direction=direction,
        summary=summary,
    )


def _classify_state(
    *,
    adx: float,
    close: float,
    ema20: float,
    ema50: float | None,
    ema20_slope_atr: float,
    ema50_slope_atr: float | None,
    plus_di: float,
    minus_di: float,
    momentum_atr: float,
    config: TrendConfig,
) -> TrendState:
    if ema50 is None or ema50_slope_atr is None:
        bullish_rules = (
            close > ema20
            and ema20_slope_atr > 0
            and plus_di > minus_di
            and momentum_atr > 0
        )
        bearish_rules = (
            close < ema20
            and ema20_slope_atr < 0
            and minus_di > plus_di
            and momentum_atr < 0
        )
    else:
        bullish_rules = (
            ema20 > ema50
            and ema50_slope_atr >= 0
            and plus_di > minus_di
            and (ema20_slope_atr > 0 or momentum_atr > 0)
        )
        bearish_rules = (
            ema20 < ema50
            and ema50_slope_atr <= 0
            and minus_di > plus_di
            and (ema20_slope_atr < 0 or momentum_atr < 0)
        )
    directional_rules_met = bullish_rules or bearish_rules
    if adx < float(config.adx_trendless_below):
        return TrendState.SIDEWAYS
    if adx < float(config.adx_established_at):
        return TrendState.TRANSITION if directional_rules_met else TrendState.SIDEWAYS
    if bullish_rules:
        return TrendState.BULLISH
    if bearish_rules:
        return TrendState.BEARISH
    return TrendState.TRANSITION


def _classify_strength(adx: float, config: TrendConfig) -> TrendStrength:
    if adx < float(config.adx_trendless_below):
        return TrendStrength.NO_TREND
    if adx < float(config.adx_established_at):
        return TrendStrength.DEVELOPING
    return TrendStrength.ESTABLISHED


def _classify_phase(
    state: TrendState,
    close: float,
    ema20: float,
    ema50: float | None,
) -> TrendPhase:
    if state in {TrendState.PROVISIONAL_BULLISH, TrendState.PROVISIONAL_BEARISH}:
        return TrendPhase.EMERGING
    if state == TrendState.BULLISH:
        if close >= ema20:
            return TrendPhase.IMPULSE
        if ema50 is None or close >= ema50:
            return TrendPhase.PULLBACK
        return TrendPhase.REVERSAL_RISK
    if state == TrendState.BEARISH:
        if close <= ema20:
            return TrendPhase.IMPULSE
        if ema50 is None or close <= ema50:
            return TrendPhase.PULLBACK
        return TrendPhase.REVERSAL_RISK
    if state == TrendState.SIDEWAYS:
        return TrendPhase.CONSOLIDATION
    if state == TrendState.TRANSITION:
        return TrendPhase.EMERGING
    return TrendPhase.UNDETERMINED


def _trend_sign(state: TrendState) -> int:
    if state in {TrendState.BULLISH, TrendState.PROVISIONAL_BULLISH}:
        return 1
    if state in {TrendState.BEARISH, TrendState.PROVISIONAL_BEARISH}:
        return -1
    return 0


def _trend_health(
    *,
    state: TrendState,
    phase: TrendPhase,
    strength: TrendStrength,
    adx: float,
    plus_di: float,
    minus_di: float,
    ema20_slope_atr: float,
    ema50_slope_atr: float | None,
    ema50: float | None,
    ema20: float,
    close: float,
    atr: float,
    momentum_atr: float,
    prior_adx: float | None,
    prior_plus_di: float | None,
    prior_minus_di: float | None,
    prior_ema20: float | None,
    prior_ema50: float | None,
    prior_atr: float | None,
    prior_momentum_atr: float | None,
    config: TrendConfig,
) -> TrendHealthAssessment:
    sign = _trend_sign(state)
    aligned_di_spread = sign * (plus_di - minus_di)
    aligned_ema_separation = (
        None if ema50 is None or atr == 0 else sign * (ema20 - ema50) / atr
    )
    aligned_momentum = sign * momentum_atr
    extension = 0.0 if atr == 0 else sign * (close - ema20) / atr

    adx_change = None if prior_adx is None else adx - prior_adx
    aligned_di_change = (
        None
        if prior_plus_di is None or prior_minus_di is None
        else aligned_di_spread - (sign * (prior_plus_di - prior_minus_di))
    )
    prior_ema_separation = (
        None
        if prior_ema20 is None
        or prior_ema50 is None
        or prior_atr is None
        or prior_atr == 0
        else sign * (prior_ema20 - prior_ema50) / prior_atr
    )
    aligned_ema_change = (
        None
        if aligned_ema_separation is None or prior_ema_separation is None
        else aligned_ema_separation - prior_ema_separation
    )
    aligned_momentum_change = (
        None
        if prior_momentum_atr is None
        else aligned_momentum - (sign * prior_momentum_atr)
    )

    deterioration: list[str] = []
    if adx_change is not None and adx_change <= -float(config.adx_deterioration):
        deterioration.append("adx_falling")
    if (
        aligned_di_change is not None
        and aligned_di_change <= -float(config.di_spread_deterioration)
    ):
        deterioration.append("directional_spread_narrowing")
    if (
        aligned_ema_change is not None
        and aligned_ema_change <= -float(config.ema_separation_deterioration_atr)
    ):
        deterioration.append("ema_separation_contracting")
    if (
        aligned_momentum_change is not None
        and aligned_momentum_change <= -float(config.momentum_deterioration_atr)
    ):
        deterioration.append("momentum_decelerating")

    if (
        state in {TrendState.SIDEWAYS, TrendState.INSUFFICIENT_DATA}
        or strength == TrendStrength.NO_TREND
    ):
        health_state = TrendHealthState.NO_TREND
        summary = "Confirmed evidence does not support a directional trend."
    elif state in {
        TrendState.PROVISIONAL_BULLISH,
        TrendState.PROVISIONAL_BEARISH,
        TrendState.TRANSITION,
    } or strength == TrendStrength.DEVELOPING:
        health_state = TrendHealthState.DEVELOPING
        summary = "Directional evidence is still developing and cannot be labelled healthy yet."
    elif phase == TrendPhase.REVERSAL_RISK or (
        aligned_ema_separation is not None
        and aligned_ema_separation <= 0
        and aligned_di_spread <= 0
    ):
        health_state = TrendHealthState.REVERSAL_RISK
        summary = "Confirmed trend structure has failed its EMA50 or directional-alignment test."
    elif extension >= float(config.extension_atr) and len(deterioration) >= 2:
        health_state = TrendHealthState.EXHAUSTED
        summary = (
            "Trend is unusually extended while multiple internal-strength measures deteriorate."
        )
    elif extension >= float(config.extension_atr):
        health_state = TrendHealthState.EXTENDED
        summary = (
            "Trend is unusually extended from EMA20; this is not by itself a reversal signal."
        )
    elif (
        phase == TrendPhase.PULLBACK
        and (aligned_ema_separation is None or aligned_ema_separation > 0)
        and aligned_di_spread > 0
        and (ema50_slope_atr is None or sign * ema50_slope_atr >= 0)
    ):
        health_state = TrendHealthState.HEALTHY_PULLBACK
        summary = "Pullback remains inside the established EMA and DMI trend structure."
    elif len(deterioration) >= 2:
        health_state = TrendHealthState.WEAKENING
        summary = (
            "Trend direction remains established, but multiple strength trajectories are weakening."
        )
    elif (
        aligned_di_spread > 0
        and sign * ema20_slope_atr > 0
        and aligned_momentum > 0
        and (aligned_ema_separation is None or aligned_ema_separation > 0)
    ):
        health_state = TrendHealthState.HEALTHY
        summary = "Direction, strength, EMA structure, and momentum remain broadly aligned."
    else:
        health_state = TrendHealthState.MIXED
        summary = "Trend is established, but current health evidence is mixed."

    return TrendHealthAssessment(
        state=health_state,
        trajectory_bars=config.slope_lookback,
        metrics=TrendHealthMetrics(
            adx_change=_rounded(adx_change) if adx_change is not None else None,
            aligned_di_spread=_rounded(aligned_di_spread),
            aligned_di_spread_change=(
                _rounded(aligned_di_change) if aligned_di_change is not None else None
            ),
            aligned_ema_separation_atr=(
                _rounded(aligned_ema_separation)
                if aligned_ema_separation is not None
                else None
            ),
            aligned_ema_separation_change_atr=(
                _rounded(aligned_ema_change) if aligned_ema_change is not None else None
            ),
            aligned_momentum_atr=_rounded(aligned_momentum),
            aligned_momentum_change_atr=(
                _rounded(aligned_momentum_change)
                if aligned_momentum_change is not None
                else None
            ),
            extension_from_ema20_atr=_rounded(extension),
        ),
        deterioration_signals=tuple(deterioration),
        summary=summary,
    )


def _developing_pulse(
    frame: TimeframeSnapshot,
    *,
    metrics: TrendMetrics,
    confirmed_close: float,
    atr: float,
    config: TrendConfig,
) -> DevelopingTrendPulse | None:
    candle = frame.developing_candle
    if candle is None:
        return None
    live_close = float(candle.close)
    change_pct = 0.0 if confirmed_close == 0 else ((live_close / confirmed_close) - 1.0) * 100.0
    displacement_atr = 0.0 if atr == 0 else (live_close - confirmed_close) / atr
    threshold = float(config.developing_pressure_atr)
    pressure = (
        DevelopingPressure.UP
        if displacement_atr >= threshold
        else DevelopingPressure.DOWN
        if displacement_atr <= -threshold
        else DevelopingPressure.FLAT
    )
    ema20 = float(metrics.ema20)
    relation = (
        PriceRelation.ABOVE
        if live_close > ema20
        else PriceRelation.BELOW
        if live_close < ema20
        else PriceRelation.AT
    )
    return DevelopingTrendPulse(
        observed_at=candle.observed_at,
        completion_ratio=candle.completion_ratio,
        close=candle.close,
        change_from_confirmed_pct=_rounded(change_pct),
        displacement_atr=_rounded(displacement_atr),
        relation_to_confirmed_ema20=relation,
        pressure=pressure,
    )


def _unavailable_assessment(
    frame: TimeframeSnapshot,
    config: TrendConfig,
    reason: str,
    *,
    status: DataStatus = DataStatus.INSUFFICIENT_DATA,
) -> TimeframeTrendAssessment:
    return TimeframeTrendAssessment(
        timeframe=frame.timeframe,
        status=status,
        candles_used=len(frame.confirmed_candles),
        required_candles=config.minimum_history,
        history_tier=HistoryTier.INSUFFICIENT,
        confirmed_through=frame.confirmed_through,
        state=TrendState.INSUFFICIENT_DATA,
        phase=TrendPhase.UNDETERMINED,
        strength=TrendStrength.UNAVAILABLE,
        reason=reason,
        quality_flags=frame.quality_flags,
    )


def analyze_timeframe_trend(
    frame: TimeframeSnapshot,
    config: TrendConfig = DEFAULT_TREND_CONFIG,
) -> TimeframeTrendAssessment:
    if frame.status != DataStatus.READY:
        return _unavailable_assessment(
            frame,
            config,
            frame.reason or f"source timeframe status is {frame.status}",
            status=frame.status,
        )
    candles = frame.confirmed_candles
    if len(candles) < config.minimum_history:
        return _unavailable_assessment(
            frame,
            config,
            f"requires at least {config.minimum_history} confirmed candles; "
            f"received {len(candles)}",
        )

    closes = [float(candle.close) for candle in candles]
    ema20_series = _ema(closes, config.ema_fast_period)
    ema50_series = _ema(closes, config.ema_slow_period)
    ema200_series = _ema(closes, config.ema_long_period)
    atr_series = _wilder_average(_true_ranges(candles), config.adx_period)
    adx, plus_di, minus_di = _latest_dmi(candles, config.adx_period)

    ema20 = ema20_series[-1]
    ema50 = ema50_series[-1]
    prior_ema20 = ema20_series[-1 - config.slope_lookback]
    prior_ema50 = ema50_series[-1 - config.slope_lookback]
    atr = atr_series[-1]
    if ema20 is None or prior_ema20 is None or atr is None:
        return _unavailable_assessment(frame, config, "indicator warm-up is incomplete")

    close = closes[-1]
    ema20_slope_atr = 0.0 if atr == 0 else (ema20 - prior_ema20) / atr
    ema50_slope_atr = (
        None
        if ema50 is None or prior_ema50 is None
        else 0.0
        if atr == 0
        else (ema50 - prior_ema50) / atr
    )
    momentum_atr = 0.0 if atr == 0 else (close - closes[-1 - config.momentum_lookback]) / atr
    persistence_start = len(closes) - config.persistence_lookback
    persistence_pairs = [
        (closes[index], ema20_series[index])
        for index in range(persistence_start, len(closes))
        if ema20_series[index] is not None
    ]
    above_ratio = (
        sum(price > average for price, average in persistence_pairs) / len(persistence_pairs)
        if len(persistence_pairs) == config.persistence_lookback
        else None
    )

    evidence_items = [
        _evidence(
            "price_vs_ema20",
            close - ema20,
            f"Close {close:.2f} versus EMA20 {ema20:.2f}.",
        ),
        _evidence(
            "ema20_slope",
            ema20_slope_atr,
            f"EMA20 changed {ema20_slope_atr:.2f} ATR over {config.slope_lookback} bars.",
        ),
        _evidence(
            "dmi_direction",
            plus_di - minus_di,
            f"+DI {plus_di:.2f} versus -DI {minus_di:.2f}.",
        ),
        _evidence(
            "time_series_momentum",
            momentum_atr,
            f"{config.momentum_lookback}-bar displacement is {momentum_atr:.2f} ATR.",
        ),
    ]
    quality_flags = list(frame.quality_flags)
    if ema50 is None:
        quality_flags.append("ema50_unavailable")
    else:
        evidence_items.append(
            _evidence(
                "ema20_vs_ema50",
                ema20 - ema50,
                f"EMA20 {ema20:.2f} versus EMA50 {ema50:.2f}.",
            )
        )
    if ema50_slope_atr is None:
        quality_flags.append("ema50_slope_unavailable")
    else:
        evidence_items.append(
            _evidence(
                "ema50_slope",
                ema50_slope_atr,
                f"EMA50 changed {ema50_slope_atr:.2f} ATR over {config.slope_lookback} bars.",
            )
        )
    if above_ratio is None:
        quality_flags.append("ema20_persistence_unavailable")
    else:
        evidence_items.append(
            _evidence(
                "ema20_persistence",
                above_ratio - 0.5,
                f"{above_ratio * 100:.0f}% of the last "
                f"{config.persistence_lookback} closes are above EMA20.",
            )
        )
    evidence = tuple(evidence_items)
    state = _classify_state(
        adx=adx,
        close=close,
        ema20=ema20,
        ema50=ema50,
        ema20_slope_atr=ema20_slope_atr,
        ema50_slope_atr=ema50_slope_atr,
        plus_di=plus_di,
        minus_di=minus_di,
        momentum_atr=momentum_atr,
        config=config,
    )
    history_tier = (
        HistoryTier.LONG_HISTORY
        if len(candles) >= config.long_history
        else HistoryTier.STANDARD
        if len(candles) >= config.standard_history
        else HistoryTier.EARLY
    )
    if history_tier == HistoryTier.EARLY:
        if state == TrendState.BULLISH:
            state = TrendState.PROVISIONAL_BULLISH
        elif state == TrendState.BEARISH:
            state = TrendState.PROVISIONAL_BEARISH
    metrics = TrendMetrics(
        close=_rounded(close),
        ema20=_rounded(ema20),
        ema50=_rounded(ema50) if ema50 is not None else None,
        ema200=_rounded(ema200_series[-1]) if ema200_series[-1] is not None else None,
        atr14=_rounded(atr),
        atr_pct=_rounded(0.0 if close == 0 else (atr / close) * 100.0),
        ema20_slope_atr=_rounded(ema20_slope_atr),
        ema50_slope_atr=(
            _rounded(ema50_slope_atr) if ema50_slope_atr is not None else None
        ),
        adx14=_rounded(adx),
        plus_di14=_rounded(plus_di),
        minus_di14=_rounded(minus_di),
        momentum_20_atr=_rounded(momentum_atr),
        above_ema20_ratio=(
            _rounded(above_ratio, "0.000001") if above_ratio is not None else None
        ),
    )
    phase = _classify_phase(state, close, ema20, ema50)
    trajectory_ready = len(candles) >= config.minimum_history + config.slope_lookback
    if trajectory_ready:
        prior_adx, prior_plus_di, prior_minus_di = _latest_dmi(
            candles[: -config.slope_lookback], config.adx_period
        )
        prior_index = len(closes) - 1 - config.slope_lookback
        prior_atr_value = atr_series[prior_index]
        prior_momentum_value = (
            None
            if prior_atr_value is None
            else 0.0
            if prior_atr_value == 0
            else (
                closes[prior_index]
                - closes[prior_index - config.momentum_lookback]
            )
            / prior_atr_value
        )
    else:
        prior_adx = prior_plus_di = prior_minus_di = None
        prior_atr_value = prior_momentum_value = None
    health = _trend_health(
        state=state,
        phase=phase,
        strength=_classify_strength(adx, config),
        adx=adx,
        plus_di=plus_di,
        minus_di=minus_di,
        ema20_slope_atr=ema20_slope_atr,
        ema50_slope_atr=ema50_slope_atr,
        ema50=ema50,
        ema20=ema20,
        close=close,
        atr=atr,
        momentum_atr=momentum_atr,
        prior_adx=prior_adx,
        prior_plus_di=prior_plus_di,
        prior_minus_di=prior_minus_di,
        prior_ema20=(
            ema20_series[-1 - config.slope_lookback] if trajectory_ready else None
        ),
        prior_ema50=(
            ema50_series[-1 - config.slope_lookback] if trajectory_ready else None
        ),
        prior_atr=prior_atr_value,
        prior_momentum_atr=prior_momentum_value,
        config=config,
    )
    if ema200_series[-1] is None:
        quality_flags.append("ema200_unavailable")
    else:
        quality_flags.append(
            "close_above_ema200_context"
            if close > ema200_series[-1]
            else "close_below_ema200_context"
            if close < ema200_series[-1]
            else "close_at_ema200_context"
        )
    return TimeframeTrendAssessment(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        candles_used=len(candles),
        required_candles=config.minimum_history,
        history_tier=history_tier,
        confirmed_through=frame.confirmed_through,
        state=state,
        phase=phase,
        strength=_classify_strength(adx, config),
        metrics=metrics,
        evidence=evidence,
        health=health,
        developing_pulse=_developing_pulse(
            frame,
            metrics=metrics,
            confirmed_close=close,
            atr=atr,
            config=config,
        ),
        quality_flags=tuple(quality_flags),
    )


def _multi_timeframe(assessments: tuple[TimeframeTrendAssessment, ...]) -> MultiTimeframeTrend:
    ready = {item.timeframe: item for item in assessments if item.status == DataStatus.READY}
    available_timeframes = tuple(timeframe for timeframe in TIMEFRAME_ORDER if timeframe in ready)
    missing_timeframes = tuple(timeframe for timeframe in TIMEFRAME_ORDER if timeframe not in ready)
    if not ready:
        return MultiTimeframeTrend(
            bias=TrendBias.INSUFFICIENT_DATA,
            bias_scope=BiasScope.NONE,
            context=TrendContext.INSUFFICIENT_DATA,
            available_timeframes=(),
            missing_timeframes=missing_timeframes,
            higher_timeframe_alignment="UNAVAILABLE",
            summary="No timeframe has enough confirmed history for trend analysis.",
        )

    monthly = ready.get(MarketTimeframe.MONTHLY)
    weekly = ready.get(MarketTimeframe.WEEKLY)
    daily = ready.get(MarketTimeframe.DAILY)
    hourly = ready.get(MarketTimeframe.HOURLY)
    fifteen = ready.get(MarketTimeframe.FIFTEEN_MINUTES)

    pair_candidates = (
        (
            BiasScope.FULL_HTF,
            MarketTimeframe.MONTHLY,
            MarketTimeframe.WEEKLY,
            monthly,
            weekly,
            (daily, hourly),
        ),
        (
            BiasScope.WEEKLY_LED,
            MarketTimeframe.WEEKLY,
            MarketTimeframe.DAILY,
            weekly,
            daily,
            (hourly, fifteen),
        ),
        (
            BiasScope.DAILY_LED,
            MarketTimeframe.DAILY,
            MarketTimeframe.HOURLY,
            daily,
            hourly,
            (fifteen,),
        ),
        (
            BiasScope.INTRADAY_ONLY,
            MarketTimeframe.HOURLY,
            MarketTimeframe.FIFTEEN_MINUTES,
            hourly,
            fifteen,
            (),
        ),
    )
    established = {TrendState.BULLISH, TrendState.BEARISH}
    for scope, anchor_tf, confirmation_tf, anchor, confirmation, lower_frames in pair_candidates:
        if anchor is None or confirmation is None:
            continue
        if anchor.state not in established or confirmation.state not in established:
            continue
        if anchor.state != confirmation.state:
            return MultiTimeframeTrend(
                bias=TrendBias.MIXED,
                bias_scope=scope,
                anchor_timeframe=anchor_tf,
                confirmation_timeframe=confirmation_tf,
                context=TrendContext.MIXED,
                available_timeframes=available_timeframes,
                missing_timeframes=missing_timeframes,
                higher_timeframe_alignment=f"{scope}_CONFLICTED",
                summary=(
                    f"{anchor_tf} and {confirmation_tf} established trends point "
                    "in opposite directions."
                ),
            )

        bullish = anchor.state == TrendState.BULLISH
        counter_state = TrendState.BEARISH if bullish else TrendState.BULLISH
        lower_countermove = any(
            item is not None
            and (
                item.phase in {TrendPhase.PULLBACK, TrendPhase.REVERSAL_RISK}
                or item.state == counter_state
            )
            for item in lower_frames
        )
        return MultiTimeframeTrend(
            bias=TrendBias.BULLISH if bullish else TrendBias.BEARISH,
            bias_scope=scope,
            anchor_timeframe=anchor_tf,
            confirmation_timeframe=confirmation_tf,
            context=(
                TrendContext.HTF_BULLISH_LOWER_PULLBACK
                if bullish and lower_countermove
                else TrendContext.HTF_BEARISH_LOWER_RALLY
                if not bullish and lower_countermove
                else TrendContext.HTF_BULLISH_ALIGNED
                if bullish
                else TrendContext.HTF_BEARISH_ALIGNED
            ),
            available_timeframes=available_timeframes,
            missing_timeframes=missing_timeframes,
            higher_timeframe_alignment=(
                f"ALIGNED_{'BULLISH' if bullish else 'BEARISH'}"
                if scope == BiasScope.FULL_HTF
                else f"{scope}_ALIGNED_{'BULLISH' if bullish else 'BEARISH'}"
            ),
            summary=(
                f"{anchor_tf} and {confirmation_tf} are aligned "
                f"{'bullish' if bullish else 'bearish'} under {scope}."
                + (" A lower-timeframe countermove is present." if lower_countermove else "")
            ),
        )

    major = [item for item in (monthly, weekly, daily) if item is not None]
    if major and all(item.state == TrendState.SIDEWAYS for item in major):
        return MultiTimeframeTrend(
            bias=TrendBias.NEUTRAL,
            bias_scope=BiasScope.NONE,
            context=TrendContext.RANGE,
            available_timeframes=available_timeframes,
            missing_timeframes=missing_timeframes,
            higher_timeframe_alignment="RANGE",
            summary="Available higher timeframes are sideways; trend-following context is absent.",
        )
    return MultiTimeframeTrend(
        bias=TrendBias.MIXED,
        bias_scope=BiasScope.NONE,
        context=TrendContext.MIXED,
        available_timeframes=available_timeframes,
        missing_timeframes=missing_timeframes,
        higher_timeframe_alignment="NOT_ALIGNED",
        summary="Higher timeframes are not jointly established in one direction.",
    )


def analyze_trend(
    snapshot: CanonicalMarketSnapshot,
    config: TrendConfig = DEFAULT_TREND_CONFIG,
) -> TrendReport:
    assessments = tuple(analyze_timeframe_trend(frame, config) for frame in snapshot.timeframes)
    ready_count = sum(item.status == DataStatus.READY for item in assessments)
    status = (
        SnapshotStatus.COMPLETE
        if ready_count == len(TIMEFRAME_ORDER)
        else SnapshotStatus.PARTIAL
        if ready_count
        else SnapshotStatus.UNAVAILABLE
    )
    report_id = sha256(f"{TREND_ENGINE_VERSION}:{snapshot.snapshot_id}".encode("utf-8")).hexdigest()
    quality_flags: list[str] = []
    if status != SnapshotStatus.COMPLETE:
        quality_flags.append(f"timeframe_coverage:{ready_count}/{len(TIMEFRAME_ORDER)}")
    if snapshot.status != SnapshotStatus.COMPLETE:
        quality_flags.append(f"source_snapshot:{snapshot.status}")
    return TrendReport(
        report_id=report_id,
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        timeframes=assessments,
        multi_timeframe=_multi_timeframe(assessments),
        quality_flags=tuple(quality_flags),
    )
