from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from typing import Literal
from types import SimpleNamespace
from app.domains.delivery_settlement import delivery_regime, comparable_delivery_regime

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import (
    CanonicalMarketSnapshot,
    CompletionRatio,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    ProviderKind,
    SnapshotStatus,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
    _is_aware,
)
from app.domains.research_v2.indicators import chaikin_money_flow, rounded, true_ranges, wilder_average
from app.domains.research_v2.market_structure import (
    MarketStructureReport,
    SwingPoint,
    analyze_market_structure,
)
from app.domains.research_v2.versions import DELIVERY_VOLUME_ENGINE_VERSION


class CoverageTier(StrEnum):
    FULL = "FULL"
    PROVISIONAL = "PROVISIONAL"


class VolumeActivity(StrEnum):
    DRY = "DRY"
    BELOW_NORMAL = "BELOW_NORMAL"
    NORMAL = "NORMAL"
    EXPANDING = "EXPANDING"
    SPIKE = "SPIKE"


class FlowDirection(StrEnum):
    RISING = "RISING"
    FALLING = "FALLING"
    FLAT = "FLAT"


class VolumeTrend(StrEnum):
    RISING = "RISING"
    FALLING = "FALLING"
    STABLE = "STABLE"
    UNAVAILABLE = "UNAVAILABLE"


class FlowIndicator(StrEnum):
    OBV = "OBV"
    ACCUMULATION_DISTRIBUTION = "ACCUMULATION_DISTRIBUTION"


class FlowDivergenceKind(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"


class DeliveryTrend(StrEnum):
    RISING = "RISING"
    FALLING = "FALLING"
    STABLE = "STABLE"
    UNAVAILABLE = "UNAVAILABLE"


class DeliveryPeriodState(StrEnum):
    CONFIRMED = "CONFIRMED"
    DEVELOPING = "DEVELOPING"


class ParticipationRead(StrEnum):
    ACCUMULATION_EVIDENCE = "ACCUMULATION_EVIDENCE"
    DISTRIBUTION_EVIDENCE = "DISTRIBUTION_EVIDENCE"
    ABSORPTION_EVIDENCE = "ABSORPTION_EVIDENCE"
    TURNOVER_WITHOUT_DELIVERY = "TURNOVER_WITHOUT_DELIVERY"
    DELIVERY_WITHOUT_VOLUME_EXPANSION = "DELIVERY_WITHOUT_VOLUME_EXPANSION"
    NEUTRAL = "NEUTRAL"


class DryUpState(StrEnum):
    NONE = "NONE"
    ACTIVE = "ACTIVE"


class DeliveryVolumeConfig(ContractModel):
    average_volume_bars: int = Field(default=20, ge=5, le=100)
    short_volume_bars: int = Field(default=5, ge=2, le=20)
    prior_volume_bars: int = Field(default=15, ge=5, le=60)
    minimum_baseline_bars: int = Field(default=5, ge=3, le=20)
    rising_ratio: Decimal = Field(default=Decimal("1.10"), gt=1)
    falling_ratio: Decimal = Field(default=Decimal("0.90"), gt=0, lt=1)
    dry_ratio: Decimal = Field(default=Decimal("0.70"), gt=0, lt=1)
    below_normal_ratio: Decimal = Field(default=Decimal("0.90"), gt=0, lt=1)
    expanding_ratio: Decimal = Field(default=Decimal("1.30"), gt=1)
    spike_ratio: Decimal = Field(default=Decimal("2.00"), gt=1)
    dry_up_minimum_bars: int = Field(default=2, ge=2, le=10)
    dry_up_lookback: int = Field(default=5, ge=2, le=15)
    cmf_period: int = Field(default=21, ge=5, le=100)
    flow_direction_lookback: int = Field(default=5, ge=2, le=20)
    flow_flat_share: Decimal = Field(default=Decimal("0.10"), ge=0, lt=1)
    delivery_elevated_ratio: Decimal = Field(default=Decimal("1.20"), gt=1)
    delivery_low_ratio: Decimal = Field(default=Decimal("0.80"), gt=0, lt=1)
    delivery_quantity_tolerance_pct_points: Decimal = Field(default=Decimal("0.10"), ge=0)
    absorption_price_atr: Decimal = Field(default=Decimal("0.25"), ge=0)
    maximum_period_aggregates: int = Field(default=12, ge=2, le=60)

    @model_validator(mode="after")
    def validate_thresholds(self) -> DeliveryVolumeConfig:
        if not self.dry_ratio < self.below_normal_ratio < Decimal("1") < self.expanding_ratio < self.spike_ratio:
            raise ValueError("volume activity thresholds must be strictly ordered")
        if self.minimum_baseline_bars > self.average_volume_bars:
            raise ValueError("minimum baseline cannot exceed the full baseline")
        if self.dry_up_minimum_bars > self.dry_up_lookback:
            raise ValueError("dry-up minimum cannot exceed its lookback")
        return self


DEFAULT_DELIVERY_VOLUME_CONFIG = DeliveryVolumeConfig()


class DeliveryObservation(ContractModel):
    daily_candle_id: str = Field(min_length=1, max_length=512)
    trading_date: date
    confirmed_at: datetime
    traded_quantity: int = Field(gt=0)
    deliverable_quantity: int | None = Field(default=None, ge=0)
    delivery_pct: Decimal = Field(ge=0, le=100)
    provider: ProviderKind = ProviderKind.NSE
    settlement_series: str | None = None

    @model_validator(mode="after")
    def validate_observation(self) -> DeliveryObservation:
        if not _is_aware(self.confirmed_at):
            raise ValueError("confirmed_at must include a timezone")
        if self.deliverable_quantity is not None and self.deliverable_quantity > self.traded_quantity:
            raise ValueError("deliverable quantity cannot exceed traded quantity")
        return self


class DeliverySeries(ContractModel):
    settlement_series: str | None = None
    settlement_as_of: date | None = None
    instrument_id: str = Field(min_length=1, max_length=256)
    status: DataStatus
    retrieved_at: datetime
    observations: tuple[DeliveryObservation, ...] = ()
    reason: str | None = None
    quality_flags: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_series(self) -> DeliverySeries:
        if not _is_aware(self.retrieved_at):
            raise ValueError("retrieved_at must include a timezone")
        dates = tuple(item.trading_date for item in self.observations)
        candle_ids = tuple(item.daily_candle_id for item in self.observations)
        if dates != tuple(sorted(dates)) or len(dates) != len(set(dates)):
            raise ValueError("delivery observations must be unique and sorted by trading_date")
        if len(candle_ids) != len(set(candle_ids)):
            raise ValueError("delivery observations require unique Daily candle IDs")
        if self.status == DataStatus.READY:
            if not self.observations or self.reason is not None:
                raise ValueError("READY delivery series requires observations and no reason")
        elif self.reason is None:
            raise ValueError("non-READY delivery series requires a reason")
        return self


class DeliveryVolumeRequest(ContractModel):
    snapshot: CanonicalMarketSnapshot
    delivery: DeliverySeries | None = None


class FlowDivergence(ContractModel):
    divergence_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    indicator: FlowIndicator
    kind: FlowDivergenceKind
    previous_swing_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    current_swing_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    previous_index: int = Field(ge=0)
    current_index: int = Field(ge=0)
    previous_price: Decimal = Field(gt=0)
    current_price: Decimal = Field(gt=0)
    previous_indicator: Decimal
    current_indicator: Decimal
    confirmed_at: datetime
    decision_eligible: Literal[False] = False


class DevelopingVolumePulse(ContractModel):
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    observed_volume: int = Field(ge=0)
    raw_ratio_to_confirmed_average: Decimal | None = Field(default=None, ge=0)
    decision_eligible: Literal[False] = False
    message: str = "Open-candle volume is an unadjusted preview; it cannot confirm participation."


class TimeframeVolumeContext(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    coverage_tier: CoverageTier | None = None
    candles_used: int = Field(ge=0)
    baseline_bars: int = Field(ge=0)
    confirmed_through: datetime | None = None
    current_volume: int | None = Field(default=None, ge=0)
    average_volume: Decimal | None = Field(default=None, ge=0)
    relative_volume: Decimal | None = Field(default=None, ge=0)
    activity: VolumeActivity | None = None
    recent_vs_prior_ratio: Decimal | None = Field(default=None, ge=0)
    trend: VolumeTrend | None = None
    dry_up_state: DryUpState | None = None
    dry_up_bars: int = Field(default=0, ge=0)
    obv: Decimal | None = None
    obv_direction: FlowDirection | None = None
    accumulation_distribution: Decimal | None = None
    accumulation_distribution_direction: FlowDirection | None = None
    cmf_21: Decimal | None = Field(default=None, ge=-1, le=1)
    divergences: tuple[FlowDivergence, ...] = ()
    developing_pulse: DevelopingVolumePulse | None = None
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False


class DeliveryPeriodAggregate(ContractModel):
    timeframe: MarketTimeframe
    state: DeliveryPeriodState
    period_candle_id: str = Field(min_length=1, max_length=512)
    calendar_start_date: date
    calendar_end_date: date
    observations_used: int = Field(ge=1)
    traded_quantity: int = Field(gt=0)
    deliverable_quantity: Decimal = Field(ge=0)
    delivery_pct: Decimal = Field(ge=0, le=100)
    confirmed_through: datetime
    decision_eligible: Literal[False] = False


class DeliveryContext(ContractModel):
    settlement_series: str | None = None
    settlement_as_of: date | None = None
    percentage_signal_applicable: bool | None = None
    status: DataStatus
    coverage_tier: CoverageTier | None = None
    observations_used: int = Field(default=0, ge=0)
    confirmed_through: datetime | None = None
    current_delivery_pct: Decimal | None = Field(default=None, ge=0, le=100)
    baseline_delivery_pct: Decimal | None = Field(default=None, ge=0, le=100)
    relative_delivery: Decimal | None = Field(default=None, ge=0)
    recent_delivery_pct: Decimal | None = Field(default=None, ge=0, le=100)
    prior_delivery_pct: Decimal | None = Field(default=None, ge=0, le=100)
    trend: DeliveryTrend | None = None
    participation: ParticipationRead | None = None
    evidence: tuple[str, ...] = ()
    weekly: tuple[DeliveryPeriodAggregate, ...] = ()
    monthly: tuple[DeliveryPeriodAggregate, ...] = ()
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False


class DeliveryVolumeReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = DELIVERY_VOLUME_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    structure_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    volume_timeframes: tuple[TimeframeVolumeContext, ...]
    delivery: DeliveryContext
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> DeliveryVolumeReport:
        if tuple(item.timeframe for item in self.volume_timeframes) != TIMEFRAME_ORDER:
            raise ValueError("volume report must contain canonical timeframe order")
        return self


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def _activity(ratio: float, config: DeliveryVolumeConfig) -> VolumeActivity:
    if ratio < float(config.dry_ratio):
        return VolumeActivity.DRY
    if ratio < float(config.below_normal_ratio):
        return VolumeActivity.BELOW_NORMAL
    if ratio < float(config.expanding_ratio):
        return VolumeActivity.NORMAL
    if ratio < float(config.spike_ratio):
        return VolumeActivity.EXPANDING
    return VolumeActivity.SPIKE


def _trend(recent: float, prior: float, config: DeliveryVolumeConfig) -> tuple[VolumeTrend, float]:
    ratio = recent / prior if prior > 0 else 0.0
    if ratio > float(config.rising_ratio):
        return VolumeTrend.RISING, ratio
    if ratio < float(config.falling_ratio):
        return VolumeTrend.FALLING, ratio
    return VolumeTrend.STABLE, ratio


def _obv(closes: list[float], volumes: list[float]) -> list[float]:
    values = [0.0]
    for index in range(1, len(closes)):
        signed = volumes[index] if closes[index] > closes[index - 1] else -volumes[index] if closes[index] < closes[index - 1] else 0.0
        values.append(values[-1] + signed)
    return values


def _adl(highs: list[float], lows: list[float], closes: list[float], volumes: list[float]) -> list[float]:
    values: list[float] = []
    current = 0.0
    for high, low, close, volume in zip(highs, lows, closes, volumes):
        multiplier = 0.0 if high == low else ((close - low) - (high - close)) / (high - low)
        current += multiplier * volume
        values.append(current)
    return values


def _flow_direction(values: list[float], volumes: list[float], config: DeliveryVolumeConfig) -> FlowDirection:
    lookback = min(config.flow_direction_lookback, len(values) - 1)
    if lookback <= 0:
        return FlowDirection.FLAT
    change = values[-1] - values[-1 - lookback]
    scale = sum(volumes[-lookback:])
    boundary = scale * float(config.flow_flat_share)
    return FlowDirection.RISING if change > boundary else FlowDirection.FALLING if change < -boundary else FlowDirection.FLAT


def _divergences(timeframe: MarketTimeframe, structure, values: list[float], indicator: FlowIndicator) -> list[FlowDivergence]:
    if structure is None:
        return []
    result: list[FlowDivergence] = []
    for layer in (structure.external, structure.internal):
        if layer is None:
            continue
        pairs: list[tuple[SwingPoint | None, SwingPoint | None, FlowDivergenceKind]] = [
            (layer.previous_low, layer.latest_low, FlowDivergenceKind.BULLISH),
            (layer.previous_high, layer.latest_high, FlowDivergenceKind.BEARISH),
        ]
        for previous, current, kind in pairs:
            if previous is None or current is None or current.origin_index >= len(values) or previous.origin_index >= len(values):
                continue
            price_diverges = current.price < previous.price if kind == FlowDivergenceKind.BULLISH else current.price > previous.price
            flow_diverges = values[current.origin_index] > values[previous.origin_index] if kind == FlowDivergenceKind.BULLISH else values[current.origin_index] < values[previous.origin_index]
            if not (price_diverges and flow_diverges):
                continue
            result.append(
                FlowDivergence(
                    divergence_id=_stable_id(DELIVERY_VOLUME_ENGINE_VERSION, timeframe, indicator, previous.swing_id, current.swing_id),
                    timeframe=timeframe,
                    indicator=indicator,
                    kind=kind,
                    previous_swing_id=previous.swing_id,
                    current_swing_id=current.swing_id,
                    previous_index=previous.origin_index,
                    current_index=current.origin_index,
                    previous_price=previous.price,
                    current_price=current.price,
                    previous_indicator=rounded(values[previous.origin_index]),
                    current_indicator=rounded(values[current.origin_index]),
                    confirmed_at=current.confirmed_at,
                )
            )
    unique = {item.divergence_id: item for item in result}
    return sorted(unique.values(), key=lambda item: (item.confirmed_at, item.divergence_id))


def analyze_timeframe_volume(
    frame: TimeframeSnapshot,
    structure=None,
    config: DeliveryVolumeConfig = DEFAULT_DELIVERY_VOLUME_CONFIG,
) -> TimeframeVolumeContext:
    candles = frame.confirmed_candles
    if frame.status != DataStatus.READY:
        return TimeframeVolumeContext(timeframe=frame.timeframe, status=frame.status, candles_used=len(candles), baseline_bars=0, confirmed_through=frame.confirmed_through, reason=frame.reason or "timeframe unavailable")
    if len(candles) < config.minimum_baseline_bars + 1:
        return TimeframeVolumeContext(timeframe=frame.timeframe, status=DataStatus.INSUFFICIENT_DATA, candles_used=len(candles), baseline_bars=max(0, len(candles) - 1), confirmed_through=frame.confirmed_through, reason=f"requires at least {config.minimum_baseline_bars + 1} confirmed candles")
    if any(candle.volume is None for candle in candles):
        return TimeframeVolumeContext(timeframe=frame.timeframe, status=DataStatus.INSUFFICIENT_DATA, candles_used=len(candles), baseline_bars=0, confirmed_through=frame.confirmed_through, reason="confirmed volume history contains missing values")
    volumes = [float(candle.volume) for candle in candles]
    if any(value <= 0 for value in volumes[-(config.average_volume_bars + 1) :]):
        return TimeframeVolumeContext(timeframe=frame.timeframe, status=DataStatus.INVALID, candles_used=len(candles), baseline_bars=0, confirmed_through=frame.confirmed_through, reason="volume must be positive in the analysis window")
    baseline_bars = min(config.average_volume_bars, len(volumes) - 1)
    baseline = _mean(volumes[-1 - baseline_bars : -1])
    relative = volumes[-1] / baseline
    coverage = CoverageTier.FULL if baseline_bars == config.average_volume_bars else CoverageTier.PROVISIONAL
    recent_prior_ratio = None
    volume_trend = VolumeTrend.UNAVAILABLE
    required_trend = config.short_volume_bars + config.prior_volume_bars
    if len(volumes) >= required_trend:
        recent = _mean(volumes[-config.short_volume_bars :])
        prior = _mean(volumes[-required_trend : -config.short_volume_bars])
        volume_trend, recent_prior_ratio = _trend(recent, prior, config)
    closes = [float(candle.close) for candle in candles]
    highs = [float(candle.high) for candle in candles]
    lows = [float(candle.low) for candle in candles]
    obv = _obv(closes, volumes)
    adl = _adl(highs, lows, closes, volumes)
    dry_count = 0
    dry_baseline_start = max(0, len(volumes) - config.dry_up_lookback - config.average_volume_bars)
    dry_baseline_end = max(dry_baseline_start, len(volumes) - config.dry_up_lookback)
    dry_baseline_values = volumes[dry_baseline_start:dry_baseline_end]
    dry_baseline = _mean(dry_baseline_values) if dry_baseline_values else baseline
    for value in reversed(volumes[-config.dry_up_lookback :]):
        if value < dry_baseline * float(config.dry_ratio):
            dry_count += 1
        else:
            break
    developing = None
    if frame.developing_candle is not None and frame.developing_candle.volume is not None:
        developing = DevelopingVolumePulse(
            observed_at=frame.developing_candle.observed_at,
            completion_ratio=frame.developing_candle.completion_ratio,
            observed_volume=frame.developing_candle.volume,
            raw_ratio_to_confirmed_average=rounded(frame.developing_candle.volume / baseline),
        )
    divergences = [
        *_divergences(frame.timeframe, structure, obv, FlowIndicator.OBV),
        *_divergences(frame.timeframe, structure, adl, FlowIndicator.ACCUMULATION_DISTRIBUTION),
    ]
    flags = ("provisional_volume_baseline",) if coverage == CoverageTier.PROVISIONAL else ()
    return TimeframeVolumeContext(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        coverage_tier=coverage,
        candles_used=len(candles),
        baseline_bars=baseline_bars,
        confirmed_through=frame.confirmed_through,
        current_volume=int(volumes[-1]),
        average_volume=rounded(baseline),
        relative_volume=rounded(relative),
        activity=_activity(relative, config),
        recent_vs_prior_ratio=None if recent_prior_ratio is None else rounded(recent_prior_ratio),
        trend=volume_trend,
        dry_up_state=DryUpState.ACTIVE if dry_count >= config.dry_up_minimum_bars else DryUpState.NONE,
        dry_up_bars=dry_count,
        obv=rounded(obv[-1]),
        obv_direction=_flow_direction(obv, volumes, config),
        accumulation_distribution=rounded(adl[-1]),
        accumulation_distribution_direction=_flow_direction(adl, volumes, config),
        cmf_21=None if (cmf := chaikin_money_flow(highs, lows, closes, volumes, config.cmf_period)) is None else rounded(cmf),
        divergences=tuple(sorted(divergences, key=lambda item: (item.confirmed_at, item.indicator, item.divergence_id))),
        developing_pulse=developing,
        quality_flags=flags,
    )


def _weighted_delivery(observations: list[DeliveryObservation]) -> tuple[Decimal, Decimal, Decimal]:
    traded = sum((Decimal(item.traded_quantity) for item in observations), start=Decimal("0"))
    deliverable = sum(
        (
            Decimal(item.deliverable_quantity)
            if item.deliverable_quantity is not None
            else Decimal(item.traded_quantity) * item.delivery_pct / Decimal("100")
            for item in observations
        ),
        start=Decimal("0"),
    )
    return traded, deliverable, Decimal("0") if traded <= 0 else deliverable / traded * Decimal("100")


def _period_aggregates(
    frame: TimeframeSnapshot,
    observations: tuple[DeliveryObservation, ...],
    config: DeliveryVolumeConfig,
) -> tuple[DeliveryPeriodAggregate, ...]:
    periods = [(candle, DeliveryPeriodState.CONFIRMED) for candle in frame.confirmed_candles]
    if frame.developing_candle is not None:
        periods.append((frame.developing_candle, DeliveryPeriodState.DEVELOPING))
    result: list[DeliveryPeriodAggregate] = []
    for candle, state in periods[-config.maximum_period_aggregates :]:
        start = candle.start_at.date()
        end = candle.end_at.date()
        selected = [item for item in observations if start <= item.trading_date <= end and item.confirmed_at <= candle.observed_at]
        if not selected:
            continue
        traded, deliverable, percentage = _weighted_delivery(selected)
        if traded <= 0:
            continue
        result.append(
            DeliveryPeriodAggregate(
                timeframe=frame.timeframe,
                state=state,
                period_candle_id=candle.candle_id,
                calendar_start_date=candle.trading_date,
                calendar_end_date=end,
                observations_used=len(selected),
                traded_quantity=int(traded),
                deliverable_quantity=rounded(deliverable),
                delivery_pct=rounded(percentage),
                confirmed_through=max(item.confirmed_at for item in selected),
            )
        )
    return tuple(result)


def _delivery_context(
    snapshot: CanonicalMarketSnapshot,
    delivery: DeliverySeries | None,
    daily_volume: TimeframeVolumeContext,
    config: DeliveryVolumeConfig,
) -> DeliveryContext:
    if delivery is None:
        return DeliveryContext(status=DataStatus.UNAVAILABLE, reason="delivery series was not supplied")
    if delivery.instrument_id != snapshot.instrument.instrument_id:
        raise ValueError("delivery series instrument must match the canonical snapshot")
    if delivery_regime(SimpleNamespace(series=delivery.settlement_series)) == "T2T":
        return DeliveryContext(status=DataStatus.UNAVAILABLE, settlement_series=delivery.settlement_series,
            settlement_as_of=delivery.settlement_as_of, percentage_signal_applicable=False,
            reason="T2T mandatory delivery is not percentage-based accumulation; review quantity, volume, price and liquidity.",
            quality_flags=(*delivery.quality_flags, "t2t_percentage_signal_not_applicable"))
    if "postgres_nse_delivery_bridge" in delivery.quality_flags and delivery.settlement_series is None:
        return DeliveryContext(status=DataStatus.INSUFFICIENT_DATA, percentage_signal_applicable=False,
            reason="Dated NSE settlement series is unavailable; delivery-percentage confirmation is pending.", quality_flags=(*delivery.quality_flags,"settlement_series_unavailable"))
    if delivery.status not in {DataStatus.READY, DataStatus.STALE}:
        return DeliveryContext(status=delivery.status, reason=delivery.reason, quality_flags=delivery.quality_flags)
    daily = snapshot.timeframes[TIMEFRAME_ORDER.index(MarketTimeframe.DAILY)]
    daily_by_id = {candle.candle_id: candle for candle in daily.confirmed_candles}
    observations = tuple(item for item in delivery.observations if item.daily_candle_id in daily_by_id and item.confirmed_at <= snapshot.as_of)
    if len(observations) < config.minimum_baseline_bars + 1:
        return DeliveryContext(status=DataStatus.INSUFFICIENT_DATA, observations_used=len(observations), confirmed_through=max((item.confirmed_at for item in observations), default=None), reason=f"requires at least {config.minimum_baseline_bars + 1} aligned delivery observations")
    flags = list(delivery.quality_flags)
    unaligned = len(delivery.observations) - len(observations)
    if unaligned:
        flags.append(f"unaligned_delivery_observations:{unaligned}")
    for item in observations:
        candle = daily_by_id[item.daily_candle_id]
        if candle.volume is not None and candle.volume != item.traded_quantity:
            flags.append(f"traded_quantity_mismatch:{item.trading_date.isoformat()}")
        if item.deliverable_quantity is not None:
            computed = Decimal(item.deliverable_quantity) / Decimal(item.traded_quantity) * Decimal("100")
            if abs(computed - item.delivery_pct) > config.delivery_quantity_tolerance_pct_points:
                flags.append(f"delivery_percentage_mismatch:{item.trading_date.isoformat()}")
    expected = daily.confirmed_candles[-1].trading_date
    if "postgres_nse_delivery_bridge" in delivery.quality_flags:
        from app.domains.technical_screener.delivery import regular_delivery_dates
        expected_dates = [*regular_delivery_dates(expected)[-config.average_volume_bars:], expected]
    else:
        expected_dates = [bar.trading_date for bar in daily.confirmed_candles[-config.average_volume_bars-1:]]
    by_date = {item.trading_date:item for item in observations}
    required = [by_date.get(day) for day in expected_dates]
    if len(required) != config.average_volume_bars+1 or any(item is None for item in required):
        return DeliveryContext(status=DataStatus.INSUFFICIENT_DATA, observations_used=len(observations),
            confirmed_through=max((item.confirmed_at for item in observations),default=None),
            reason="A fixed current session and all prior 20 regular-session delivery records are required; missing sessions are not replaced with older rows.", quality_flags=(*delivery.quality_flags,"delivery_calendar_gap"))
    regimes = [SimpleNamespace(series=item.settlement_series) for item in required]
    if delivery_regime(regimes[-1]) == "T2T" or not comparable_delivery_regime(regimes):
        return DeliveryContext(status=DataStatus.INSUFFICIENT_DATA, observations_used=len(observations),
            settlement_series=required[-1].settlement_series, settlement_as_of=expected, percentage_signal_applicable=False,
            reason="T2T mandatory delivery or a settlement-series change: a comparable percentage baseline is not applicable/pending.", quality_flags=(*delivery.quality_flags,"settlement_baseline_not_comparable"))
    baseline_bars = config.average_volume_bars
    baseline_items = required[:-1]
    _, _, baseline_pct = _weighted_delivery(baseline_items)
    current = required[-1]
    if baseline_pct <= 0:
        return DeliveryContext(status=DataStatus.INSUFFICIENT_DATA, observations_used=len(observations),reason="A positive delivery baseline is required for a relative percentage.")
    relative = float(current.delivery_pct / baseline_pct)
    coverage = CoverageTier.FULL if baseline_bars == config.average_volume_bars else CoverageTier.PROVISIONAL
    trend = DeliveryTrend.UNAVAILABLE
    recent_pct = prior_pct = None
    total_window = config.short_volume_bars + config.prior_volume_bars
    if len(observations) >= total_window:
        _, _, recent_pct = _weighted_delivery(list(required[-config.short_volume_bars :]))
        _, _, prior_pct = _weighted_delivery(list(required[-total_window : -config.short_volume_bars]))
        ratio = float(recent_pct / prior_pct) if prior_pct > 0 else 0.0
        trend = DeliveryTrend.RISING if ratio > float(config.rising_ratio) else DeliveryTrend.FALLING if ratio < float(config.falling_ratio) else DeliveryTrend.STABLE
    current_candle = daily_by_id[current.daily_candle_id]
    current_index = daily.confirmed_candles.index(current_candle)
    participation = ParticipationRead.NEUTRAL
    evidence: list[str] = []
    atrs = wilder_average(true_ranges(daily.confirmed_candles), 14)
    if current_index > 0:
        previous = daily.confirmed_candles[current_index - 1]
        change = float(current_candle.close - previous.close)
        atr = atrs[current_index] or float(current_candle.high - current_candle.low)
        elevated = relative >= float(config.delivery_elevated_ratio)
        low_delivery = relative <= float(config.delivery_low_ratio)
        high_volume = daily_volume.activity in {VolumeActivity.EXPANDING, VolumeActivity.SPIKE}
        flat_price = abs(change) <= atr * float(config.absorption_price_atr) if atr > 0 else change == 0
        if elevated and high_volume and flat_price:
            participation = ParticipationRead.ABSORPTION_EVIDENCE
            evidence.append("elevated delivery and expanding volume closed with limited price progress")
        elif elevated and high_volume and change > 0:
            participation = ParticipationRead.ACCUMULATION_EVIDENCE
            evidence.append("price advanced with elevated delivery and expanding confirmed volume")
        elif elevated and high_volume and change < 0:
            participation = ParticipationRead.DISTRIBUTION_EVIDENCE
            evidence.append("price declined with elevated delivery and expanding confirmed volume")
        elif low_delivery and high_volume:
            participation = ParticipationRead.TURNOVER_WITHOUT_DELIVERY
            evidence.append("confirmed volume expanded while delivery participation stayed below its own baseline")
        elif elevated:
            participation = ParticipationRead.DELIVERY_WITHOUT_VOLUME_EXPANSION
            evidence.append("delivery participation was elevated without confirmed volume expansion")
    if coverage == CoverageTier.PROVISIONAL:
        flags.append("provisional_delivery_baseline")
    weekly_frame = snapshot.timeframes[TIMEFRAME_ORDER.index(MarketTimeframe.WEEKLY)]
    monthly_frame = snapshot.timeframes[TIMEFRAME_ORDER.index(MarketTimeframe.MONTHLY)]
    return DeliveryContext(
        status=delivery.status,
        settlement_series=current.settlement_series,
        settlement_as_of=current.trading_date,
        percentage_signal_applicable=True,
        coverage_tier=coverage,
        observations_used=len(observations),
        confirmed_through=observations[-1].confirmed_at,
        current_delivery_pct=current.delivery_pct,
        baseline_delivery_pct=rounded(baseline_pct),
        relative_delivery=rounded(relative),
        recent_delivery_pct=None if recent_pct is None else rounded(recent_pct),
        prior_delivery_pct=None if prior_pct is None else rounded(prior_pct),
        trend=trend,
        participation=participation,
        evidence=tuple(evidence),
        weekly=_period_aggregates(weekly_frame, observations, config),
        monthly=_period_aggregates(monthly_frame, observations, config),
        quality_flags=tuple(sorted(set(flags))),
        reason=delivery.reason,
    )


def analyze_delivery_volume(
    snapshot: CanonicalMarketSnapshot,
    delivery: DeliverySeries | None = None,
    config: DeliveryVolumeConfig = DEFAULT_DELIVERY_VOLUME_CONFIG,
    structure: MarketStructureReport | None = None,
) -> DeliveryVolumeReport:
    structure = structure or analyze_market_structure(snapshot)
    if structure.snapshot_id != snapshot.snapshot_id:
        raise ValueError("structure report must belong to the supplied snapshot")
    structures = {item.timeframe: item for item in structure.timeframes}
    volume_timeframes = tuple(
        analyze_timeframe_volume(frame, structures[frame.timeframe], config)
        for frame in snapshot.timeframes
    )
    ready = sum(item.status == DataStatus.READY for item in volume_timeframes)
    status = SnapshotStatus.COMPLETE if ready == len(TIMEFRAME_ORDER) else SnapshotStatus.PARTIAL if ready else SnapshotStatus.UNAVAILABLE
    daily_volume = volume_timeframes[TIMEFRAME_ORDER.index(MarketTimeframe.DAILY)]
    delivery_context = _delivery_context(snapshot, delivery, daily_volume, config)
    flags: list[str] = []
    if status != SnapshotStatus.COMPLETE:
        flags.append(f"volume_timeframe_coverage:{ready}/{len(TIMEFRAME_ORDER)}")
    if delivery_context.status != DataStatus.READY:
        flags.append(f"delivery:{delivery_context.status.value.lower()}")
    delivery_identity = "no-delivery" if delivery is None else _stable_id(delivery.model_dump_json())
    return DeliveryVolumeReport(
        report_id=_stable_id(DELIVERY_VOLUME_ENGINE_VERSION, snapshot.snapshot_id, structure.report_id, delivery_identity),
        snapshot_id=snapshot.snapshot_id,
        structure_report_id=structure.report_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        volume_timeframes=volume_timeframes,
        delivery=delivery_context,
        quality_flags=tuple(flags),
    )
