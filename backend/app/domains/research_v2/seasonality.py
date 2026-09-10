from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from statistics import mean, median, stdev
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CandleState,
    CanonicalMarketSnapshot,
    CompletionRatio,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    ProviderKind,
    TIMEFRAME_ORDER,
    _is_aware,
)
from app.domains.research_v2.indicators import rounded
from app.domains.research_v2.versions import SEASONALITY_ENGINE_VERSION


MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


class MonthlyReturnBasis(StrEnum):
    PREVIOUS_MONTH_CLOSE_TO_MONTH_END_CLOSE = "PREVIOUS_MONTH_CLOSE_TO_MONTH_END_CLOSE"
    FIRST_SESSION_OPEN_TO_MONTH_END_CLOSE = "FIRST_SESSION_OPEN_TO_MONTH_END_CLOSE"


class MonthCoverage(StrEnum):
    FULL_TRADING_MONTH = "FULL_TRADING_MONTH"
    PARTIAL_LISTING_MONTH = "PARTIAL_LISTING_MONTH"
    UNKNOWN = "UNKNOWN"


class SeasonalitySampleTier(StrEnum):
    INSUFFICIENT = "INSUFFICIENT"
    PROVISIONAL = "PROVISIONAL"
    ESTABLISHED = "ESTABLISHED"


class SeasonalTendency(StrEnum):
    POSITIVE_TENDENCY = "POSITIVE_TENDENCY"
    NEGATIVE_TENDENCY = "NEGATIVE_TENDENCY"
    MIXED = "MIXED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class SeasonalStability(StrEnum):
    CONSISTENT = "CONSISTENT"
    VARIABLE = "VARIABLE"
    RECENTLY_SHIFTED = "RECENTLY_SHIFTED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class OutlierSensitivity(StrEnum):
    NOT_DETECTED = "NOT_DETECTED"
    PRESENT = "PRESENT"
    MATERIAL = "MATERIAL"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class SeasonalityConfig(ContractModel):
    minimum_sample: int = Field(default=5, ge=3, le=30)
    established_sample: int = Field(default=8, ge=5, le=40)
    recent_years: int = Field(default=3, ge=2, le=10)
    flat_return_pct: Decimal = Field(default=Decimal("0.10"), ge=0, le=2)
    tendency_median_pct: Decimal = Field(default=Decimal("0.50"), ge=0, le=10)
    tendency_frequency_pct: Decimal = Field(default=Decimal("60"), ge=50, le=100)
    consistent_frequency_pct: Decimal = Field(default=Decimal("70"), ge=50, le=100)
    material_mean_median_gap_pct: Decimal = Field(default=Decimal("1.00"), ge=0, le=20)

    @model_validator(mode="after")
    def validate_sample_tiers(self) -> SeasonalityConfig:
        if self.established_sample < self.minimum_sample:
            raise ValueError("established_sample cannot be below minimum_sample")
        return self


DEFAULT_SEASONALITY_CONFIG = SeasonalityConfig()


class MonthlyReturnObservation(ContractModel):
    year: int = Field(ge=1900, le=2200)
    month: int = Field(ge=1, le=12)
    return_pct: Decimal
    state: CandleState
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    first_session_date: date | None = None
    last_session_date: date | None = None
    coverage: MonthCoverage = MonthCoverage.UNKNOWN

    @model_validator(mode="after")
    def validate_observation(self) -> MonthlyReturnObservation:
        if not _is_aware(self.observed_at):
            raise ValueError("observed_at must include a timezone")
        for value in (self.first_session_date, self.last_session_date):
            if value is not None and (value.year != self.year or value.month != self.month):
                raise ValueError("session dates must belong to the observation year and month")
        if (
            self.first_session_date is not None
            and self.last_session_date is not None
            and self.last_session_date < self.first_session_date
        ):
            raise ValueError("last_session_date cannot predate first_session_date")
        if self.state == CandleState.CONFIRMED:
            if self.completion_ratio != Decimal("1"):
                raise ValueError("confirmed monthly returns require completion_ratio=1")
            if self.last_session_date is not None and self.observed_at.date() < self.last_session_date:
                raise ValueError("confirmed monthly return cannot be observed before the last session")
        elif self.completion_ratio is not None and self.completion_ratio >= 1:
            raise ValueError("developing monthly return completion must be below 1")
        return self


class SeasonalitySeries(ContractModel):
    instrument_id: str = Field(min_length=1, max_length=256)
    status: DataStatus
    provider: ProviderKind
    retrieved_at: datetime
    adjustment_mode: AdjustmentMode = AdjustmentMode.UNKNOWN
    return_basis: MonthlyReturnBasis
    observations: tuple[MonthlyReturnObservation, ...] = ()
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None

    @model_validator(mode="after")
    def validate_series(self) -> SeasonalitySeries:
        if not _is_aware(self.retrieved_at):
            raise ValueError("retrieved_at must include a timezone")
        keys = tuple((item.year, item.month, item.state) for item in self.observations)
        if len(keys) != len(set(keys)):
            raise ValueError("monthly observations must be unique per year, month, and state")
        order = tuple((item.year, item.month, item.state.value) for item in self.observations)
        if order != tuple(sorted(order)):
            raise ValueError("monthly observations must be sorted by year, month, and state")
        if self.status == DataStatus.READY:
            if not self.observations:
                raise ValueError("READY seasonality data requires observations")
            if self.reason is not None:
                raise ValueError("READY seasonality data cannot carry a reason")
        elif self.reason is None:
            raise ValueError("non-READY seasonality data requires a reason")
        return self


class SeasonalityRequest(ContractModel):
    snapshot: CanonicalMarketSnapshot
    history: SeasonalitySeries


class ExtremeMonthReturn(ContractModel):
    year: int
    return_pct: Decimal


class CalendarMonthProfile(ContractModel):
    month: int = Field(ge=1, le=12)
    month_name: str
    status: DataStatus
    sample_tier: SeasonalitySampleTier
    sample_size: int = Field(ge=0)
    years: tuple[int, ...] = ()
    mean_return_pct: Decimal | None = None
    median_return_pct: Decimal | None = None
    standard_deviation_pct: Decimal | None = Field(default=None, ge=0)
    lower_quartile_pct: Decimal | None = None
    upper_quartile_pct: Decimal | None = None
    interquartile_range_pct: Decimal | None = Field(default=None, ge=0)
    positive_count: int = Field(default=0, ge=0)
    negative_count: int = Field(default=0, ge=0)
    flat_count: int = Field(default=0, ge=0)
    positive_frequency_pct: Decimal | None = Field(default=None, ge=0, le=100)
    negative_frequency_pct: Decimal | None = Field(default=None, ge=0, le=100)
    average_positive_return_pct: Decimal | None = None
    average_negative_return_pct: Decimal | None = None
    best_observation: ExtremeMonthReturn | None = None
    worst_observation: ExtremeMonthReturn | None = None
    recent_sample_size: int = Field(default=0, ge=0)
    recent_mean_return_pct: Decimal | None = None
    recent_median_return_pct: Decimal | None = None
    tendency: SeasonalTendency
    stability: SeasonalStability
    outlier_sensitivity: OutlierSensitivity
    outlier_years: tuple[int, ...] = ()
    evidence: tuple[str, ...] = ()
    decision_eligible: Literal[False] = False


class DevelopingMonthPreview(ContractModel):
    year: int
    month: int = Field(ge=1, le=12)
    month_name: str
    return_pct: Decimal
    basis: MonthlyReturnBasis
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    sessions_elapsed: int | None = Field(default=None, ge=0)
    expected_sessions: int | None = Field(default=None, ge=0)
    source: str
    decision_eligible: Literal[False] = False
    message: str = "The forming month is provisional and is excluded from historical seasonality statistics."


class SeasonalityReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = SEASONALITY_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: DataStatus
    provider: ProviderKind
    retrieved_at: datetime
    adjustment_mode: AdjustmentMode
    return_basis: MonthlyReturnBasis
    historical_observations_received: int = Field(ge=0)
    historical_observations_used: int = Field(ge=0)
    history_start_year: int | None = None
    history_end_year: int | None = None
    current_month: int = Field(ge=1, le=12)
    current_month_profile: CalendarMonthProfile
    profiles: tuple[CalendarMonthProfile, ...]
    developing_preview: DevelopingMonthPreview | None = None
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _percentile(values: list[float], quantile: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * quantile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _sample_tier(size: int, config: SeasonalityConfig) -> SeasonalitySampleTier:
    if size < config.minimum_sample:
        return SeasonalitySampleTier.INSUFFICIENT
    if size < config.established_sample:
        return SeasonalitySampleTier.PROVISIONAL
    return SeasonalitySampleTier.ESTABLISHED


def _direction(value: float, threshold: float) -> int:
    return 1 if value >= threshold else -1 if value <= -threshold else 0


def _profile(
    month: int,
    observations: list[MonthlyReturnObservation],
    config: SeasonalityConfig,
) -> CalendarMonthProfile:
    if not observations:
        return CalendarMonthProfile(
            month=month,
            month_name=MONTH_NAMES[month - 1],
            status=DataStatus.INSUFFICIENT_DATA,
            sample_tier=SeasonalitySampleTier.INSUFFICIENT,
            sample_size=0,
            tendency=SeasonalTendency.INSUFFICIENT_DATA,
            stability=SeasonalStability.INSUFFICIENT_DATA,
            outlier_sensitivity=OutlierSensitivity.INSUFFICIENT_DATA,
            evidence=("no confirmed full-period observations for this calendar month",),
        )

    ordered = sorted(observations, key=lambda item: item.year)
    values = [float(item.return_pct) for item in ordered]
    size = len(values)
    tier = _sample_tier(size, config)
    flat = float(config.flat_return_pct)
    positives = [(item.year, value) for item, value in zip(ordered, values) if value > flat]
    negatives = [(item.year, value) for item, value in zip(ordered, values) if value < -flat]
    flats = size - len(positives) - len(negatives)
    average = mean(values)
    middle = median(values)
    deviation = stdev(values) if size >= 2 else 0.0
    q1 = _percentile(values, 0.25)
    q3 = _percentile(values, 0.75)
    iqr = q3 - q1
    lower_fence = q1 - 1.5 * iqr
    upper_fence = q3 + 1.5 * iqr
    outliers = tuple(item.year for item, value in zip(ordered, values) if value < lower_fence or value > upper_fence)
    positive_frequency = len(positives) / size * 100.0
    negative_frequency = len(negatives) / size * 100.0
    threshold = float(config.tendency_median_pct)
    frequency = float(config.tendency_frequency_pct)
    if tier == SeasonalitySampleTier.INSUFFICIENT:
        tendency = SeasonalTendency.INSUFFICIENT_DATA
    elif middle >= threshold and positive_frequency >= frequency:
        tendency = SeasonalTendency.POSITIVE_TENDENCY
    elif middle <= -threshold and negative_frequency >= frequency:
        tendency = SeasonalTendency.NEGATIVE_TENDENCY
    else:
        tendency = SeasonalTendency.MIXED

    recent = ordered[-config.recent_years :]
    recent_values = [float(item.return_pct) for item in recent]
    recent_average = mean(recent_values)
    recent_middle = median(recent_values)
    shifted = (
        tier != SeasonalitySampleTier.INSUFFICIENT
        and len(recent_values) >= config.recent_years
        and _direction(middle, threshold) * _direction(recent_middle, threshold) == -1
    )
    dominant_frequency = max(positive_frequency, negative_frequency)
    if tier == SeasonalitySampleTier.INSUFFICIENT:
        stability = SeasonalStability.INSUFFICIENT_DATA
    elif shifted:
        stability = SeasonalStability.RECENTLY_SHIFTED
    elif dominant_frequency >= float(config.consistent_frequency_pct):
        stability = SeasonalStability.CONSISTENT
    else:
        stability = SeasonalStability.VARIABLE

    if size < 4:
        outlier_sensitivity = OutlierSensitivity.INSUFFICIENT_DATA
    elif not outliers:
        outlier_sensitivity = OutlierSensitivity.NOT_DETECTED
    elif (
        abs(average - middle) >= float(config.material_mean_median_gap_pct)
        or _direction(average, threshold) * _direction(middle, threshold) == -1
    ):
        outlier_sensitivity = OutlierSensitivity.MATERIAL
    else:
        outlier_sensitivity = OutlierSensitivity.PRESENT

    best = max(zip(ordered, values), key=lambda item: (item[1], item[0].year))
    worst = min(zip(ordered, values), key=lambda item: (item[1], item[0].year))
    evidence = (
        f"{size} confirmed observations from {ordered[0].year} through {ordered[-1].year}",
        f"median={rounded(middle)}%, mean={rounded(average)}%",
        f"positive frequency={rounded(positive_frequency)}%, negative frequency={rounded(negative_frequency)}%",
        f"recent {len(recent_values)}-observation median={rounded(recent_middle)}%",
    )
    return CalendarMonthProfile(
        month=month,
        month_name=MONTH_NAMES[month - 1],
        status=DataStatus.READY if tier != SeasonalitySampleTier.INSUFFICIENT else DataStatus.INSUFFICIENT_DATA,
        sample_tier=tier,
        sample_size=size,
        years=tuple(item.year for item in ordered),
        mean_return_pct=rounded(average),
        median_return_pct=rounded(middle),
        standard_deviation_pct=rounded(deviation),
        lower_quartile_pct=rounded(q1),
        upper_quartile_pct=rounded(q3),
        interquartile_range_pct=rounded(iqr),
        positive_count=len(positives),
        negative_count=len(negatives),
        flat_count=flats,
        positive_frequency_pct=rounded(positive_frequency),
        negative_frequency_pct=rounded(negative_frequency),
        average_positive_return_pct=None if not positives else rounded(mean(value for _, value in positives)),
        average_negative_return_pct=None if not negatives else rounded(mean(value for _, value in negatives)),
        best_observation=ExtremeMonthReturn(year=best[0].year, return_pct=rounded(best[1])),
        worst_observation=ExtremeMonthReturn(year=worst[0].year, return_pct=rounded(worst[1])),
        recent_sample_size=len(recent_values),
        recent_mean_return_pct=rounded(recent_average),
        recent_median_return_pct=rounded(recent_middle),
        tendency=tendency,
        stability=stability,
        outlier_sensitivity=outlier_sensitivity,
        outlier_years=outliers,
        evidence=evidence,
    )


def _series_developing_preview(
    observations: tuple[MonthlyReturnObservation, ...],
    year: int,
    month: int,
    basis: MonthlyReturnBasis,
    as_of: datetime,
) -> DevelopingMonthPreview | None:
    rows = [
        item
        for item in observations
        if item.year == year
        and item.month == month
        and item.state == CandleState.DEVELOPING
        and item.observed_at <= as_of
    ]
    if not rows:
        return None
    item = max(rows, key=lambda row: row.observed_at)
    return DevelopingMonthPreview(
        year=year,
        month=month,
        month_name=MONTH_NAMES[month - 1],
        return_pct=item.return_pct,
        basis=basis,
        observed_at=item.observed_at,
        completion_ratio=item.completion_ratio,
        source="seasonality_series",
    )


def _snapshot_developing_preview(
    snapshot: CanonicalMarketSnapshot,
    history: SeasonalitySeries,
    year: int,
    month: int,
) -> DevelopingMonthPreview | None:
    frame = snapshot.timeframes[TIMEFRAME_ORDER.index(MarketTimeframe.MONTHLY)]
    developing = frame.developing_candle
    if developing is None or developing.start_at.year != year or developing.start_at.month != month:
        return None
    if (
        frame.source is not None
        and history.adjustment_mode != AdjustmentMode.UNKNOWN
        and frame.source.adjustment_mode != AdjustmentMode.UNKNOWN
        and frame.source.adjustment_mode != history.adjustment_mode
    ):
        return None
    if history.return_basis == MonthlyReturnBasis.FIRST_SESSION_OPEN_TO_MONTH_END_CLOSE:
        reference = developing.open
    else:
        if not frame.confirmed_candles:
            return None
        reference = frame.confirmed_candles[-1].close
    value = (float(developing.close) / float(reference) - 1.0) * 100.0
    return DevelopingMonthPreview(
        year=year,
        month=month,
        month_name=MONTH_NAMES[month - 1],
        return_pct=rounded(value),
        basis=history.return_basis,
        observed_at=developing.observed_at,
        completion_ratio=developing.completion_ratio,
        sessions_elapsed=frame.sessions_elapsed,
        expected_sessions=frame.expected_sessions,
        source="canonical_monthly_developing_candle",
    )


def analyze_seasonality(
    snapshot: CanonicalMarketSnapshot,
    history: SeasonalitySeries,
    config: SeasonalityConfig = DEFAULT_SEASONALITY_CONFIG,
) -> SeasonalityReport:
    if history.instrument_id != snapshot.instrument.instrument_id:
        raise ValueError("seasonality history must match the canonical snapshot instrument")
    market_now = snapshot.as_of.astimezone(ZoneInfo(snapshot.market_timezone))
    year, month = market_now.year, market_now.month
    base = dict(
        report_id=_stable_id(
            SEASONALITY_ENGINE_VERSION,
            snapshot.snapshot_id,
            history.model_dump_json(),
            config.model_dump_json(),
        ),
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        provider=history.provider,
        retrieved_at=history.retrieved_at,
        adjustment_mode=history.adjustment_mode,
        return_basis=history.return_basis,
        current_month=month,
    )
    if history.status not in {DataStatus.READY, DataStatus.STALE}:
        profiles = tuple(_profile(number, [], config) for number in range(1, 13))
        return SeasonalityReport(
            **base,
            status=history.status,
            historical_observations_received=len(history.observations),
            historical_observations_used=0,
            current_month_profile=profiles[month - 1],
            profiles=profiles,
            quality_flags=history.quality_flags,
            reason=history.reason,
        )

    flags = list(history.quality_flags)
    historical: list[MonthlyReturnObservation] = []
    for item in history.observations:
        if item.observed_at > snapshot.as_of:
            flags.append("observation_after_snapshot_as_of_excluded")
        elif item.state != CandleState.CONFIRMED:
            flags.append("developing_observation_excluded_from_history")
        elif (item.year, item.month) >= (year, month):
            flags.append("current_or_future_period_excluded_from_history")
        elif item.coverage == MonthCoverage.PARTIAL_LISTING_MONTH:
            flags.append("partial_listing_month_excluded")
        else:
            historical.append(item)
            if item.coverage == MonthCoverage.UNKNOWN:
                flags.append("month_coverage_unknown")
    profiles = tuple(
        _profile(number, [item for item in historical if item.month == number], config)
        for number in range(1, 13)
    )
    preview = _series_developing_preview(history.observations, year, month, history.return_basis, snapshot.as_of)
    if preview is None:
        preview = _snapshot_developing_preview(snapshot, history, year, month)
    usable_profiles = [item for item in profiles if item.status == DataStatus.READY]
    status = history.status if usable_profiles else DataStatus.INSUFFICIENT_DATA
    reason = history.reason if history.status == DataStatus.STALE else None
    if not usable_profiles:
        reason = "no calendar month has the configured minimum confirmed history"
    years = [item.year for item in historical]
    return SeasonalityReport(
        **base,
        status=status,
        historical_observations_received=len(history.observations),
        historical_observations_used=len(historical),
        history_start_year=min(years) if years else None,
        history_end_year=max(years) if years else None,
        current_month_profile=profiles[month - 1],
        profiles=profiles,
        developing_preview=preview,
        quality_flags=tuple(dict.fromkeys(flags)),
        reason=reason,
    )
