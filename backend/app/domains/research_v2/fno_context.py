from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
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
    TIMEFRAME_ORDER,
    _is_aware,
)
from app.domains.research_v2.indicators import rounded
from app.domains.research_v2.versions import FNO_CONTEXT_ENGINE_VERSION


class FnoEligibility(StrEnum):
    ELIGIBLE = "ELIGIBLE"
    NOT_ELIGIBLE = "NOT_ELIGIBLE"
    UNKNOWN = "UNKNOWN"


class DerivativeInstrumentKind(StrEnum):
    STOCK_FUTURE = "STOCK_FUTURE"
    INDEX_FUTURE = "INDEX_FUTURE"
    STOCK_OPTION = "STOCK_OPTION"
    INDEX_OPTION = "INDEX_OPTION"


class OptionType(StrEnum):
    CALL = "CALL"
    PUT = "PUT"


class FuturesPositioning(StrEnum):
    LONG_BUILDUP = "LONG_BUILDUP"
    SHORT_BUILDUP = "SHORT_BUILDUP"
    SHORT_COVERING = "SHORT_COVERING"
    LONG_UNWINDING = "LONG_UNWINDING"
    NO_MATERIAL_CHANGE = "NO_MATERIAL_CHANGE"
    MIXED = "MIXED"
    UNAVAILABLE = "UNAVAILABLE"


class BasisState(StrEnum):
    PREMIUM = "PREMIUM"
    DISCOUNT = "DISCOUNT"
    FLAT = "FLAT"


class RolloverState(StrEnum):
    MIGRATING_TO_NEXT = "MIGRATING_TO_NEXT"
    BUILDING_BOTH = "BUILDING_BOTH"
    UNWINDING_BOTH = "UNWINDING_BOTH"
    MIXED = "MIXED"
    NOT_IN_ROLLOVER_WINDOW = "NOT_IN_ROLLOVER_WINDOW"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class FnoContextConfig(ContractModel):
    material_price_change_pct: Decimal = Field(default=Decimal("0.25"), gt=0, le=10)
    material_oi_change_pct: Decimal = Field(default=Decimal("2.00"), gt=0, le=100)
    flat_basis_pct: Decimal = Field(default=Decimal("0.05"), ge=0, le=5)
    rollover_calendar_days: int = Field(default=7, ge=1, le=20)
    top_strikes_per_side: int = Field(default=5, ge=1, le=20)
    maximum_option_strikes: int = Field(default=500, ge=20, le=5000)


DEFAULT_FNO_CONTEXT_CONFIG = FnoContextConfig()


class FuturesObservation(ContractModel):
    contract_id: str = Field(min_length=1, max_length=256)
    instrument_kind: DerivativeInstrumentKind
    trading_date: date
    expiry: date
    state: CandleState
    observed_at: datetime
    futures_price: Decimal = Field(gt=0)
    spot_price: Decimal = Field(gt=0)
    open_interest: int = Field(ge=0)
    volume: int | None = Field(default=None, ge=0)
    completion_ratio: CompletionRatio | None = None

    @model_validator(mode="after")
    def validate_observation(self) -> FuturesObservation:
        if self.instrument_kind not in {
            DerivativeInstrumentKind.STOCK_FUTURE,
            DerivativeInstrumentKind.INDEX_FUTURE,
        }:
            raise ValueError("futures observation requires a futures instrument kind")
        if self.expiry < self.trading_date:
            raise ValueError("futures observation cannot be after contract expiry")
        if not _is_aware(self.observed_at):
            raise ValueError("observed_at must include a timezone")
        if self.state == CandleState.CONFIRMED and self.completion_ratio != Decimal("1"):
            raise ValueError("confirmed futures observation requires completion_ratio=1")
        if self.state == CandleState.DEVELOPING and self.completion_ratio is not None and self.completion_ratio >= 1:
            raise ValueError("developing futures completion must be below 1")
        return self


class OptionObservation(ContractModel):
    contract_id: str = Field(min_length=1, max_length=256)
    instrument_kind: DerivativeInstrumentKind
    trading_date: date
    expiry: date
    strike: Decimal = Field(gt=0)
    option_type: OptionType
    state: CandleState
    observed_at: datetime
    open_interest: int = Field(ge=0)
    spot_price: Decimal | None = Field(default=None, gt=0)
    volume: int | None = Field(default=None, ge=0)
    last_price: Decimal | None = Field(default=None, ge=0)
    implied_volatility: Decimal | None = Field(default=None, ge=0)
    completion_ratio: CompletionRatio | None = None

    @model_validator(mode="after")
    def validate_observation(self) -> OptionObservation:
        if self.instrument_kind not in {
            DerivativeInstrumentKind.STOCK_OPTION,
            DerivativeInstrumentKind.INDEX_OPTION,
        }:
            raise ValueError("option observation requires an option instrument kind")
        if self.expiry < self.trading_date:
            raise ValueError("option observation cannot be after contract expiry")
        if not _is_aware(self.observed_at):
            raise ValueError("observed_at must include a timezone")
        if self.state == CandleState.CONFIRMED and self.completion_ratio != Decimal("1"):
            raise ValueError("confirmed option observation requires completion_ratio=1")
        if self.state == CandleState.DEVELOPING and self.completion_ratio is not None and self.completion_ratio >= 1:
            raise ValueError("developing option completion must be below 1")
        return self


class FnoRawSeries(ContractModel):
    underlying_instrument_id: str = Field(min_length=1, max_length=256)
    eligibility: FnoEligibility
    status: DataStatus
    provider: ProviderKind
    retrieved_at: datetime
    futures: tuple[FuturesObservation, ...] = ()
    options: tuple[OptionObservation, ...] = ()
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None

    @model_validator(mode="after")
    def validate_series(self) -> FnoRawSeries:
        if not _is_aware(self.retrieved_at):
            raise ValueError("retrieved_at must include a timezone")
        future_keys = tuple((item.contract_id, item.trading_date, item.state) for item in self.futures)
        option_keys = tuple((item.contract_id, item.trading_date, item.state) for item in self.options)
        if len(future_keys) != len(set(future_keys)):
            raise ValueError("futures observations must be unique per contract, date, and state")
        if len(option_keys) != len(set(option_keys)):
            raise ValueError("option observations must be unique per contract, date, and state")
        future_order = tuple((item.observed_at, item.contract_id) for item in self.futures)
        option_order = tuple((item.observed_at, item.contract_id) for item in self.options)
        if future_order != tuple(sorted(future_order)) or option_order != tuple(sorted(option_order)):
            raise ValueError("derivatives observations must be sorted by observed_at and contract_id")
        if self.eligibility == FnoEligibility.NOT_ELIGIBLE:
            if self.futures or self.options:
                raise ValueError("non-eligible underlying cannot carry F&O observations")
            if self.status != DataStatus.UNAVAILABLE:
                raise ValueError("non-eligible underlying must have UNAVAILABLE data status")
        if self.status == DataStatus.READY:
            if self.eligibility != FnoEligibility.ELIGIBLE:
                raise ValueError("READY F&O data requires confirmed eligibility")
            if not self.futures and not self.options:
                raise ValueError("READY F&O data requires futures or options observations")
            if self.reason is not None:
                raise ValueError("READY F&O data cannot carry an unavailable reason")
        elif self.reason is None:
            raise ValueError("non-READY F&O data requires a reason")
        return self


class FnoContextRequest(ContractModel):
    snapshot: CanonicalMarketSnapshot
    derivatives: FnoRawSeries


class ExpiryFuturesSnapshot(ContractModel):
    contract_id: str
    expiry: date
    days_to_expiry: int = Field(ge=0)
    futures_price: Decimal = Field(gt=0)
    spot_price: Decimal = Field(gt=0)
    open_interest: int = Field(ge=0)
    volume: int | None = Field(default=None, ge=0)
    basis_pct: Decimal
    basis_state: BasisState


class FuturesBuildup(ContractModel):
    status: DataStatus
    contract_id: str | None = None
    expiry: date | None = None
    previous_date: date | None = None
    current_date: date | None = None
    futures_price_change_pct: Decimal | None = None
    open_interest_change: int | None = None
    open_interest_change_pct: Decimal | None = None
    positioning: FuturesPositioning = FuturesPositioning.UNAVAILABLE
    evidence: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False


class RolloverContext(ContractModel):
    status: DataStatus
    state: RolloverState
    current_expiry: date | None = None
    next_expiry: date | None = None
    days_to_current_expiry: int | None = Field(default=None, ge=0)
    current_open_interest: int | None = Field(default=None, ge=0)
    next_open_interest: int | None = Field(default=None, ge=0)
    next_series_oi_share_pct: Decimal | None = Field(default=None, ge=0, le=100)
    current_oi_change: int | None = None
    next_oi_change: int | None = None
    reason: str | None = None
    trade_authorization: Literal[False] = False


class FuturesContext(ContractModel):
    status: DataStatus
    confirmed_date: date | None = None
    front_expiry: date | None = None
    front_basis_pct: Decimal | None = None
    front_basis_state: BasisState | None = None
    expiries: tuple[ExpiryFuturesSnapshot, ...] = ()
    buildup: FuturesBuildup
    rollover: RolloverContext
    reason: str | None = None
    trade_authorization: Literal[False] = False


class OptionConcentration(ContractModel):
    strike: Decimal = Field(gt=0)
    option_type: OptionType
    open_interest: int = Field(ge=0)
    side_share_pct: Decimal = Field(ge=0, le=100)
    change_in_open_interest: int | None = None
    distance_from_spot_pct: Decimal | None = None
    decision_eligible: Literal[False] = False


class MaxPainEvidence(ContractModel):
    strike: Decimal = Field(gt=0)
    aggregate_intrinsic_payout: Decimal = Field(ge=0)
    distance_from_spot_pct: Decimal | None = None
    decision_eligible: Literal[False] = False
    message: str = "Max pain is an OI-distribution statistic, not a price target or trade trigger."


class OptionsContext(ContractModel):
    status: DataStatus
    confirmed_date: date | None = None
    expiry: date | None = None
    spot_price: Decimal | None = Field(default=None, gt=0)
    total_call_open_interest: int | None = Field(default=None, ge=0)
    total_put_open_interest: int | None = Field(default=None, ge=0)
    oi_pcr: Decimal | None = Field(default=None, ge=0)
    total_call_volume: int | None = Field(default=None, ge=0)
    total_put_volume: int | None = Field(default=None, ge=0)
    volume_pcr: Decimal | None = Field(default=None, ge=0)
    call_positive_oi_additions: int | None = Field(default=None, ge=0)
    put_positive_oi_additions: int | None = Field(default=None, ge=0)
    positive_change_oi_pcr: Decimal | None = Field(default=None, ge=0)
    change_coverage_contracts: int = Field(default=0, ge=0)
    atm_strike: Decimal | None = Field(default=None, gt=0)
    atm_implied_volatility: Decimal | None = Field(default=None, ge=0)
    top_call_concentrations: tuple[OptionConcentration, ...] = ()
    top_put_concentrations: tuple[OptionConcentration, ...] = ()
    top_call_additions: tuple[OptionConcentration, ...] = ()
    top_put_additions: tuple[OptionConcentration, ...] = ()
    max_pain: MaxPainEvidence | None = None
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False


class DevelopingFuturesPulse(ContractModel):
    contract_id: str
    expiry: date
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    futures_price: Decimal = Field(gt=0)
    spot_price: Decimal = Field(gt=0)
    open_interest: int = Field(ge=0)
    price_change_from_confirmed_pct: Decimal | None = None
    oi_change_from_confirmed_pct: Decimal | None = None
    provisional_positioning: FuturesPositioning
    decision_eligible: Literal[False] = False
    message: str = "Live futures positioning is provisional and cannot replace confirmed EOD context."


class DevelopingOptionsPulse(ContractModel):
    expiry: date
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    total_call_open_interest: int = Field(ge=0)
    total_put_open_interest: int = Field(ge=0)
    oi_pcr: Decimal | None = Field(default=None, ge=0)
    decision_eligible: Literal[False] = False
    message: str = "Live option-chain OI is provisional and cannot confirm an EOD derivatives state."


class DevelopingFnoPulse(ContractModel):
    futures: DevelopingFuturesPulse | None = None
    options: DevelopingOptionsPulse | None = None
    decision_eligible: Literal[False] = False


class FnoContextReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = FNO_CONTEXT_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    eligibility: FnoEligibility
    status: DataStatus
    provider: ProviderKind
    retrieved_at: datetime
    futures: FuturesContext
    options: OptionsContext
    developing_pulse: DevelopingFnoPulse | None = None
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _pct_change(previous: Decimal, current: Decimal) -> float:
    return (float(current) / float(previous) - 1.0) * 100.0


def _basis(futures_price: Decimal, spot_price: Decimal, config: FnoContextConfig) -> tuple[Decimal, BasisState]:
    value = (float(futures_price) / float(spot_price) - 1.0) * 100.0
    flat = float(config.flat_basis_pct)
    state = BasisState.PREMIUM if value > flat else BasisState.DISCOUNT if value < -flat else BasisState.FLAT
    return rounded(value), state


def _positioning(price_change: float, oi_change: float, config: FnoContextConfig) -> FuturesPositioning:
    price_material = abs(price_change) >= float(config.material_price_change_pct)
    oi_material = abs(oi_change) >= float(config.material_oi_change_pct)
    if not price_material and not oi_material:
        return FuturesPositioning.NO_MATERIAL_CHANGE
    if not price_material or not oi_material:
        return FuturesPositioning.MIXED
    if price_change > 0 and oi_change > 0:
        return FuturesPositioning.LONG_BUILDUP
    if price_change < 0 and oi_change > 0:
        return FuturesPositioning.SHORT_BUILDUP
    if price_change > 0 and oi_change < 0:
        return FuturesPositioning.SHORT_COVERING
    return FuturesPositioning.LONG_UNWINDING


def _confirmed_futures(raw: FnoRawSeries, as_of: datetime) -> list[FuturesObservation]:
    return [item for item in raw.futures if item.state == CandleState.CONFIRMED and item.observed_at <= as_of]


def _previous_future(
    confirmed: list[FuturesObservation],
    current: FuturesObservation,
) -> FuturesObservation | None:
    matches = [
        item
        for item in confirmed
        if item.contract_id == current.contract_id and item.trading_date < current.trading_date
    ]
    return max(matches, key=lambda item: (item.trading_date, item.observed_at), default=None)


def _buildup(
    confirmed: list[FuturesObservation],
    front: FuturesObservation,
    config: FnoContextConfig,
) -> FuturesBuildup:
    previous = _previous_future(confirmed, front)
    if previous is None:
        return FuturesBuildup(status=DataStatus.INSUFFICIENT_DATA, contract_id=front.contract_id, expiry=front.expiry, current_date=front.trading_date, reason="same-contract previous confirmed observation is unavailable")
    price_change = _pct_change(previous.futures_price, front.futures_price)
    oi_absolute = front.open_interest - previous.open_interest
    if previous.open_interest <= 0:
        return FuturesBuildup(status=DataStatus.INSUFFICIENT_DATA, contract_id=front.contract_id, expiry=front.expiry, previous_date=previous.trading_date, current_date=front.trading_date, open_interest_change=oi_absolute, reason="previous same-contract OI must be positive")
    oi_change = oi_absolute / previous.open_interest * 100.0
    state = _positioning(price_change, oi_change, config)
    return FuturesBuildup(
        status=DataStatus.READY,
        contract_id=front.contract_id,
        expiry=front.expiry,
        previous_date=previous.trading_date,
        current_date=front.trading_date,
        futures_price_change_pct=rounded(price_change),
        open_interest_change=oi_absolute,
        open_interest_change_pct=rounded(oi_change),
        positioning=state,
        evidence=(
            f"same contract futures price change={rounded(price_change)}%",
            f"same contract open interest change={rounded(oi_change)}%",
        ),
    )


def _rollover(
    current_rows: list[FuturesObservation],
    confirmed: list[FuturesObservation],
    as_of_date: date,
    config: FnoContextConfig,
) -> RolloverContext:
    if len(current_rows) < 2:
        return RolloverContext(status=DataStatus.INSUFFICIENT_DATA, state=RolloverState.INSUFFICIENT_DATA, reason="requires current and next active futures expiries")
    current, next_contract = current_rows[:2]
    total = current.open_interest + next_contract.open_interest
    share = None if total <= 0 else next_contract.open_interest / total * 100.0
    days = (current.expiry - as_of_date).days
    previous_current = _previous_future(confirmed, current)
    previous_next = _previous_future(confirmed, next_contract)
    current_change = None if previous_current is None else current.open_interest - previous_current.open_interest
    next_change = None if previous_next is None else next_contract.open_interest - previous_next.open_interest
    if days > config.rollover_calendar_days:
        state = RolloverState.NOT_IN_ROLLOVER_WINDOW
        status = DataStatus.READY
        reason = "next-series OI share is descriptive outside the configured rollover window"
    elif current_change is None or next_change is None:
        state = RolloverState.INSUFFICIENT_DATA
        status = DataStatus.INSUFFICIENT_DATA
        reason = "same-contract prior OI is required for both expiries"
    elif current_change < 0 < next_change:
        state = RolloverState.MIGRATING_TO_NEXT
        status = DataStatus.READY
        reason = None
    elif current_change > 0 and next_change > 0:
        state = RolloverState.BUILDING_BOTH
        status = DataStatus.READY
        reason = None
    elif current_change < 0 and next_change < 0:
        state = RolloverState.UNWINDING_BOTH
        status = DataStatus.READY
        reason = None
    else:
        state = RolloverState.MIXED
        status = DataStatus.READY
        reason = None
    return RolloverContext(
        status=status,
        state=state,
        current_expiry=current.expiry,
        next_expiry=next_contract.expiry,
        days_to_current_expiry=days,
        current_open_interest=current.open_interest,
        next_open_interest=next_contract.open_interest,
        next_series_oi_share_pct=None if share is None else rounded(share),
        current_oi_change=current_change,
        next_oi_change=next_change,
        reason=reason,
    )


def _futures_context(raw: FnoRawSeries, as_of: datetime, config: FnoContextConfig) -> FuturesContext:
    confirmed = _confirmed_futures(raw, as_of)
    if not confirmed:
        unavailable = FuturesBuildup(status=DataStatus.UNAVAILABLE, reason="no confirmed futures observations")
        rollover = RolloverContext(status=DataStatus.UNAVAILABLE, state=RolloverState.INSUFFICIENT_DATA, reason="no confirmed futures observations")
        return FuturesContext(status=DataStatus.UNAVAILABLE, buildup=unavailable, rollover=rollover, reason="no confirmed futures observations")
    latest_date = max(item.trading_date for item in confirmed)
    current_rows = sorted(
        (item for item in confirmed if item.trading_date == latest_date and item.expiry >= as_of.date()),
        key=lambda item: (item.expiry, item.contract_id),
    )
    if not current_rows:
        unavailable = FuturesBuildup(status=DataStatus.INSUFFICIENT_DATA, reason="no active confirmed futures contract")
        rollover = RolloverContext(status=DataStatus.INSUFFICIENT_DATA, state=RolloverState.INSUFFICIENT_DATA, reason="no active confirmed futures contract")
        return FuturesContext(status=DataStatus.INSUFFICIENT_DATA, buildup=unavailable, rollover=rollover, reason="no active confirmed futures contract")
    snapshots: list[ExpiryFuturesSnapshot] = []
    for item in current_rows:
        basis, basis_state = _basis(item.futures_price, item.spot_price, config)
        snapshots.append(
            ExpiryFuturesSnapshot(
                contract_id=item.contract_id,
                expiry=item.expiry,
                days_to_expiry=(item.expiry - latest_date).days,
                futures_price=item.futures_price,
                spot_price=item.spot_price,
                open_interest=item.open_interest,
                volume=item.volume,
                basis_pct=basis,
                basis_state=basis_state,
            )
        )
    front = snapshots[0]
    return FuturesContext(
        status=DataStatus.READY,
        confirmed_date=latest_date,
        front_expiry=front.expiry,
        front_basis_pct=front.basis_pct,
        front_basis_state=front.basis_state,
        expiries=tuple(snapshots),
        buildup=_buildup(confirmed, current_rows[0], config),
        rollover=_rollover(current_rows, confirmed, as_of.date(), config),
    )


def _confirmed_options(raw: FnoRawSeries, as_of: datetime) -> list[OptionObservation]:
    return [item for item in raw.options if item.state == CandleState.CONFIRMED and item.observed_at <= as_of]


def _previous_option(
    confirmed: list[OptionObservation],
    current: OptionObservation,
) -> OptionObservation | None:
    matches = [
        item
        for item in confirmed
        if item.contract_id == current.contract_id and item.trading_date < current.trading_date
    ]
    return max(matches, key=lambda item: (item.trading_date, item.observed_at), default=None)


def _concentrations(
    rows: list[OptionObservation],
    option_type: OptionType,
    total: int,
    spot: Decimal | None,
    changes: dict[str, int],
    config: FnoContextConfig,
    *,
    additions_only: bool = False,
) -> tuple[OptionConcentration, ...]:
    selected = [item for item in rows if item.option_type == option_type]
    if additions_only:
        selected = [item for item in selected if changes.get(item.contract_id, 0) > 0]
        selected.sort(key=lambda item: (changes.get(item.contract_id, 0), item.open_interest), reverse=True)
    else:
        selected.sort(key=lambda item: item.open_interest, reverse=True)
    result = []
    for item in selected[: config.top_strikes_per_side]:
        distance = None if spot is None else (float(item.strike) / float(spot) - 1.0) * 100.0
        result.append(
            OptionConcentration(
                strike=item.strike,
                option_type=option_type,
                open_interest=item.open_interest,
                side_share_pct=rounded(item.open_interest / total * 100.0) if total > 0 else Decimal("0"),
                change_in_open_interest=changes.get(item.contract_id),
                distance_from_spot_pct=None if distance is None else rounded(distance),
            )
        )
    return tuple(result)


def _max_pain(
    rows: list[OptionObservation],
    spot: Decimal | None,
    config: FnoContextConfig,
) -> MaxPainEvidence | None:
    strikes = sorted({item.strike for item in rows})
    if not strikes or len(strikes) > config.maximum_option_strikes:
        return None
    calls = [(item.strike, item.open_interest) for item in rows if item.option_type == OptionType.CALL]
    puts = [(item.strike, item.open_interest) for item in rows if item.option_type == OptionType.PUT]
    if not calls or not puts:
        return None
    payouts: list[tuple[Decimal, Decimal]] = []
    for settlement in strikes:
        call_payout = sum((Decimal(oi) * max(settlement - strike, Decimal("0")) for strike, oi in calls), start=Decimal("0"))
        put_payout = sum((Decimal(oi) * max(strike - settlement, Decimal("0")) for strike, oi in puts), start=Decimal("0"))
        payouts.append((settlement, call_payout + put_payout))
    strike, payout = min(payouts, key=lambda item: (item[1], item[0]))
    distance = None if spot is None else (float(strike) / float(spot) - 1.0) * 100.0
    return MaxPainEvidence(
        strike=strike,
        aggregate_intrinsic_payout=payout,
        distance_from_spot_pct=None if distance is None else rounded(distance),
    )


def _spot_reference(snapshot: CanonicalMarketSnapshot, trading_date: date) -> Decimal | None:
    daily = snapshot.timeframes[TIMEFRAME_ORDER.index(MarketTimeframe.DAILY)]
    matches = [item for item in daily.confirmed_candles if item.trading_date == trading_date]
    return matches[-1].close if matches else None


def _options_context(
    snapshot: CanonicalMarketSnapshot,
    raw: FnoRawSeries,
    as_of: datetime,
    config: FnoContextConfig,
) -> OptionsContext:
    confirmed = _confirmed_options(raw, as_of)
    if not confirmed:
        return OptionsContext(status=DataStatus.UNAVAILABLE, reason="no confirmed option-chain observations")
    latest_date = max(item.trading_date for item in confirmed)
    active_expiries = sorted({item.expiry for item in confirmed if item.trading_date == latest_date and item.expiry >= as_of.date()})
    if not active_expiries:
        return OptionsContext(status=DataStatus.INSUFFICIENT_DATA, confirmed_date=latest_date, reason="no active confirmed option expiry")
    expiry = active_expiries[0]
    rows = [item for item in confirmed if item.trading_date == latest_date and item.expiry == expiry]
    calls = [item for item in rows if item.option_type == OptionType.CALL]
    puts = [item for item in rows if item.option_type == OptionType.PUT]
    if not calls or not puts:
        return OptionsContext(status=DataStatus.INSUFFICIENT_DATA, confirmed_date=latest_date, expiry=expiry, reason="nearest expiry requires both call and put observations")
    total_calls = sum(item.open_interest for item in calls)
    total_puts = sum(item.open_interest for item in puts)
    call_volume = None if any(item.volume is None for item in calls) else sum(item.volume or 0 for item in calls)
    put_volume = None if any(item.volume is None for item in puts) else sum(item.volume or 0 for item in puts)
    changes: dict[str, int] = {}
    for item in rows:
        previous = _previous_option(confirmed, item)
        if previous is not None:
            changes[item.contract_id] = item.open_interest - previous.open_interest
    call_additions = sum(max(changes.get(item.contract_id, 0), 0) for item in calls)
    put_additions = sum(max(changes.get(item.contract_id, 0), 0) for item in puts)
    flags: list[str] = []
    raw_spots = {item.spot_price for item in rows if item.spot_price is not None}
    canonical_spot = _spot_reference(snapshot, latest_date)
    if len(raw_spots) == 1:
        spot = next(iter(raw_spots))
        if canonical_spot is not None and canonical_spot != spot:
            flags.append("option_chain_spot_differs_from_canonical_close")
    elif len(raw_spots) > 1:
        spot = canonical_spot
        flags.append("inconsistent_option_chain_spot_values")
    else:
        spot = canonical_spot
    if spot is None:
        flags.append("exact_confirmed_spot_unavailable")
    if call_volume is None or put_volume is None:
        flags.append("option_volume_incomplete")
    all_strikes = sorted({item.strike for item in rows})
    atm = min(all_strikes, key=lambda strike: abs(strike - spot)) if spot is not None else None
    atm_iv = None
    if atm is not None:
        ivs = [item.implied_volatility for item in rows if item.strike == atm and item.implied_volatility is not None]
        if ivs:
            atm_iv = sum(ivs, start=Decimal("0")) / Decimal(len(ivs))
    return OptionsContext(
        status=DataStatus.READY,
        confirmed_date=latest_date,
        expiry=expiry,
        spot_price=spot,
        total_call_open_interest=total_calls,
        total_put_open_interest=total_puts,
        oi_pcr=None if total_calls <= 0 else rounded(total_puts / total_calls),
        total_call_volume=call_volume,
        total_put_volume=put_volume,
        volume_pcr=None if call_volume is None or put_volume is None or call_volume <= 0 else rounded(put_volume / call_volume),
        call_positive_oi_additions=call_additions,
        put_positive_oi_additions=put_additions,
        positive_change_oi_pcr=None if call_additions <= 0 else rounded(put_additions / call_additions),
        change_coverage_contracts=len(changes),
        atm_strike=atm,
        atm_implied_volatility=None if atm_iv is None else rounded(float(atm_iv)),
        top_call_concentrations=_concentrations(rows, OptionType.CALL, total_calls, spot, changes, config),
        top_put_concentrations=_concentrations(rows, OptionType.PUT, total_puts, spot, changes, config),
        top_call_additions=_concentrations(rows, OptionType.CALL, total_calls, spot, changes, config, additions_only=True),
        top_put_additions=_concentrations(rows, OptionType.PUT, total_puts, spot, changes, config, additions_only=True),
        max_pain=_max_pain(rows, spot, config),
        quality_flags=tuple(flags),
    )


def _developing_pulse(
    raw: FnoRawSeries,
    confirmed_futures: FuturesContext,
    confirmed_options: OptionsContext,
    as_of: datetime,
    config: FnoContextConfig,
) -> DevelopingFnoPulse | None:
    future_rows = [item for item in raw.futures if item.state == CandleState.DEVELOPING and item.observed_at <= as_of and item.expiry >= as_of.date()]
    option_rows = [item for item in raw.options if item.state == CandleState.DEVELOPING and item.observed_at <= as_of and item.expiry >= as_of.date()]
    future_pulse = None
    if future_rows:
        latest_date = max(item.trading_date for item in future_rows)
        current = min((item for item in future_rows if item.trading_date == latest_date), key=lambda item: (item.expiry, item.contract_id))
        reference = next((item for item in confirmed_futures.expiries if item.contract_id == current.contract_id), None)
        price_change = None if reference is None else _pct_change(reference.futures_price, current.futures_price)
        oi_change = None if reference is None or reference.open_interest <= 0 else (current.open_interest - reference.open_interest) / reference.open_interest * 100.0
        positioning = FuturesPositioning.UNAVAILABLE if price_change is None or oi_change is None else _positioning(price_change, oi_change, config)
        future_pulse = DevelopingFuturesPulse(
            contract_id=current.contract_id,
            expiry=current.expiry,
            observed_at=current.observed_at,
            completion_ratio=current.completion_ratio,
            futures_price=current.futures_price,
            spot_price=current.spot_price,
            open_interest=current.open_interest,
            price_change_from_confirmed_pct=None if price_change is None else rounded(price_change),
            oi_change_from_confirmed_pct=None if oi_change is None else rounded(oi_change),
            provisional_positioning=positioning,
        )
    options_pulse = None
    if option_rows:
        latest_date = max(item.trading_date for item in option_rows)
        expiry = min(item.expiry for item in option_rows if item.trading_date == latest_date)
        rows = [item for item in option_rows if item.trading_date == latest_date and item.expiry == expiry]
        calls = sum(item.open_interest for item in rows if item.option_type == OptionType.CALL)
        puts = sum(item.open_interest for item in rows if item.option_type == OptionType.PUT)
        completion_values = [item.completion_ratio for item in rows if item.completion_ratio is not None]
        options_pulse = DevelopingOptionsPulse(
            expiry=expiry,
            observed_at=max(item.observed_at for item in rows),
            completion_ratio=min(completion_values) if completion_values else None,
            total_call_open_interest=calls,
            total_put_open_interest=puts,
            oi_pcr=None if calls <= 0 else rounded(puts / calls),
        )
    if future_pulse is None and options_pulse is None:
        return None
    return DevelopingFnoPulse(futures=future_pulse, options=options_pulse)


def _empty_context(status: DataStatus, reason: str) -> tuple[FuturesContext, OptionsContext]:
    futures = FuturesContext(
        status=status,
        buildup=FuturesBuildup(status=status, reason=reason),
        rollover=RolloverContext(status=status, state=RolloverState.INSUFFICIENT_DATA, reason=reason),
        reason=reason,
    )
    return futures, OptionsContext(status=status, reason=reason)


def analyze_fno_context(
    snapshot: CanonicalMarketSnapshot,
    derivatives: FnoRawSeries,
    config: FnoContextConfig = DEFAULT_FNO_CONTEXT_CONFIG,
) -> FnoContextReport:
    if derivatives.underlying_instrument_id != snapshot.instrument.instrument_id:
        raise ValueError("F&O underlying must match the canonical snapshot instrument")
    if derivatives.status not in {DataStatus.READY, DataStatus.STALE}:
        reason = derivatives.reason or "F&O data unavailable"
        futures, options = _empty_context(derivatives.status, reason)
        return FnoContextReport(
            report_id=_stable_id(FNO_CONTEXT_ENGINE_VERSION, snapshot.snapshot_id, derivatives.model_dump_json()),
            snapshot_id=snapshot.snapshot_id,
            instrument_id=snapshot.instrument.instrument_id,
            symbol=snapshot.instrument.trading_symbol,
            as_of=snapshot.as_of,
            eligibility=derivatives.eligibility,
            status=derivatives.status,
            provider=derivatives.provider,
            retrieved_at=derivatives.retrieved_at,
            futures=futures,
            options=options,
            quality_flags=derivatives.quality_flags,
            reason=reason,
        )
    futures = _futures_context(derivatives, snapshot.as_of, config)
    options = _options_context(snapshot, derivatives, snapshot.as_of, config)
    ready = sum(item.status == DataStatus.READY for item in (futures, options))
    status = (
        DataStatus.STALE
        if derivatives.status == DataStatus.STALE
        else DataStatus.READY
        if ready
        else DataStatus.INSUFFICIENT_DATA
    )
    flags = list(derivatives.quality_flags)
    if futures.status != DataStatus.READY:
        flags.append(f"futures:{futures.status.value.lower()}")
    if options.status != DataStatus.READY:
        flags.append(f"options:{options.status.value.lower()}")
    pulse = _developing_pulse(derivatives, futures, options, snapshot.as_of, config)
    return FnoContextReport(
        report_id=_stable_id(FNO_CONTEXT_ENGINE_VERSION, snapshot.snapshot_id, derivatives.model_dump_json()),
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        eligibility=derivatives.eligibility,
        status=status,
        provider=derivatives.provider,
        retrieved_at=derivatives.retrieved_at,
        futures=futures,
        options=options,
        developing_pulse=pulse,
        quality_flags=tuple(flags),
        reason=derivatives.reason,
    )
