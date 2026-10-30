from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import (
    CandleState,
    DataStatus,
    MarketTimeframe,
    ProviderKind,
    TIMEFRAME_ORDER,
)
from app.domains.research_v2.fno_context import (
    BasisState,
    DerivativeInstrumentKind,
    FnoEligibility,
    FnoRawSeries,
    FuturesObservation,
    FuturesPositioning,
    OptionObservation,
    OptionType,
    RolloverState,
    analyze_fno_context,
)
from app.main import app
from tests.research_v2.helpers import AS_OF, INSTRUMENT, snapshot


CURRENT_DATE = AS_OF.date()
PREVIOUS_DATE = CURRENT_DATE - timedelta(days=1)
FRONT_EXPIRY = CURRENT_DATE + timedelta(days=7)
NEXT_EXPIRY = CURRENT_DATE + timedelta(days=35)


def _snapshot():
    return snapshot({timeframe: [100.0] * 40 for timeframe in TIMEFRAME_ORDER})


def _future(
    contract: str,
    trading_date: date,
    expiry: date,
    price: float,
    oi: int,
    *,
    state: CandleState = CandleState.CONFIRMED,
    spot: float = 100,
) -> FuturesObservation:
    return FuturesObservation(
        contract_id=contract,
        instrument_kind=DerivativeInstrumentKind.STOCK_FUTURE,
        trading_date=trading_date,
        expiry=expiry,
        state=state,
        observed_at=AS_OF if trading_date == CURRENT_DATE else AS_OF - timedelta(days=1),
        futures_price=Decimal(str(price)),
        spot_price=Decimal(str(spot)),
        open_interest=oi,
        volume=10_000,
        completion_ratio=Decimal("1") if state == CandleState.CONFIRMED else Decimal("0.5"),
    )


def _option(
    strike: int,
    option_type: OptionType,
    trading_date: date,
    oi: int,
    *,
    state: CandleState = CandleState.CONFIRMED,
    expiry: date = FRONT_EXPIRY,
    iv: float | None = None,
) -> OptionObservation:
    suffix = "CE" if option_type == OptionType.CALL else "PE"
    return OptionObservation(
        contract_id=f"OPT:{expiry}:{strike}:{suffix}",
        instrument_kind=DerivativeInstrumentKind.STOCK_OPTION,
        trading_date=trading_date,
        expiry=expiry,
        strike=Decimal(str(strike)),
        option_type=option_type,
        state=state,
        observed_at=AS_OF if trading_date == CURRENT_DATE else AS_OF - timedelta(days=1),
        open_interest=oi,
        spot_price=Decimal("100"),
        volume=5_000,
        last_price=Decimal("5"),
        implied_volatility=None if iv is None else Decimal(str(iv)),
        completion_ratio=Decimal("1") if state == CandleState.CONFIRMED else Decimal("0.5"),
    )


def _options(*, developing: bool = False) -> list[OptionObservation]:
    previous = {
        (90, OptionType.CALL): 80,
        (100, OptionType.CALL): 250,
        (110, OptionType.CALL): 500,
        (90, OptionType.PUT): 600,
        (100, OptionType.PUT): 280,
        (110, OptionType.PUT): 200,
    }
    current = {
        (90, OptionType.CALL): 100,
        (100, OptionType.CALL): 300,
        (110, OptionType.CALL): 600,
        (90, OptionType.PUT): 700,
        (100, OptionType.PUT): 300,
        (110, OptionType.PUT): 200,
    }
    rows = [
        _option(strike, kind, PREVIOUS_DATE, oi, iv=20 if strike == 100 else None)
        for (strike, kind), oi in previous.items()
    ]
    rows.extend(
        _option(strike, kind, CURRENT_DATE, oi, iv=20 if kind == OptionType.CALL and strike == 100 else 22 if kind == OptionType.PUT and strike == 100 else None)
        for (strike, kind), oi in current.items()
    )
    if developing:
        rows.extend(
            _option(strike, kind, CURRENT_DATE, oi + 50, state=CandleState.DEVELOPING)
            for (strike, kind), oi in current.items()
        )
    return rows


def _raw(
    *,
    front_price: float = 102,
    front_oi: int = 1200,
    next_oi: int = 600,
    front_expiry: date = FRONT_EXPIRY,
    include_options: bool = True,
    developing: bool = False,
) -> FnoRawSeries:
    front_contract = f"FUT:{front_expiry}"
    rows = [
        _future(front_contract, PREVIOUS_DATE, front_expiry, 100, 1000),
        _future(f"FUT:{NEXT_EXPIRY}", PREVIOUS_DATE, NEXT_EXPIRY, 101, 400),
        _future(front_contract, CURRENT_DATE, front_expiry, front_price, front_oi),
        _future(f"FUT:{NEXT_EXPIRY}", CURRENT_DATE, NEXT_EXPIRY, 103, next_oi),
    ]
    if developing:
        rows.append(
            _future(
                front_contract,
                CURRENT_DATE,
                front_expiry,
                front_price + 2,
                front_oi + 200,
                state=CandleState.DEVELOPING,
            )
        )
    rows.sort(key=lambda item: (item.observed_at, item.contract_id))
    options = _options(developing=developing) if include_options else []
    options.sort(key=lambda item: (item.observed_at, item.contract_id))
    return FnoRawSeries(
        underlying_instrument_id=INSTRUMENT.instrument_id,
        eligibility=FnoEligibility.ELIGIBLE,
        status=DataStatus.READY,
        provider=ProviderKind.NSE,
        retrieved_at=AS_OF,
        futures=tuple(rows),
        options=tuple(options),
    )


def test_same_contract_price_and_oi_create_long_buildup_and_basis() -> None:
    report = analyze_fno_context(_snapshot(), _raw())

    assert report.futures.buildup.positioning == FuturesPositioning.LONG_BUILDUP
    assert report.futures.buildup.futures_price_change_pct == Decimal("2.0000")
    assert report.futures.buildup.open_interest_change_pct == Decimal("20.0000")
    assert report.futures.front_basis_pct == Decimal("2.0000")
    assert report.futures.front_basis_state == BasisState.PREMIUM


@pytest.mark.parametrize(
    ("price", "oi", "expected"),
    [
        (98, 1200, FuturesPositioning.SHORT_BUILDUP),
        (102, 800, FuturesPositioning.SHORT_COVERING),
        (98, 800, FuturesPositioning.LONG_UNWINDING),
        (100.1, 1010, FuturesPositioning.NO_MATERIAL_CHANGE),
    ],
)
def test_four_way_positioning_and_noise_boundary(price, oi, expected) -> None:
    report = analyze_fno_context(_snapshot(), _raw(front_price=price, front_oi=oi))
    assert report.futures.buildup.positioning == expected


def test_rollover_requires_actual_front_unwind_and_next_build() -> None:
    report = analyze_fno_context(_snapshot(), _raw(front_oi=800, next_oi=600))
    rollover = report.futures.rollover

    assert rollover.state == RolloverState.MIGRATING_TO_NEXT
    assert rollover.current_oi_change == -200
    assert rollover.next_oi_change == 200
    assert rollover.next_series_oi_share_pct == Decimal("42.8571")


def test_next_series_share_outside_roll_window_is_not_called_rollover_strength() -> None:
    later = CURRENT_DATE + timedelta(days=14)
    report = analyze_fno_context(_snapshot(), _raw(front_expiry=later))

    assert report.futures.rollover.state == RolloverState.NOT_IN_ROLLOVER_WINDOW
    assert "descriptive" in report.futures.rollover.reason


def test_options_keep_pcr_concentrations_atm_iv_and_max_pain_separate() -> None:
    options = analyze_fno_context(_snapshot(), _raw()).options

    assert options.total_call_open_interest == 1000
    assert options.total_put_open_interest == 1200
    assert options.oi_pcr == Decimal("1.2000")
    assert options.total_call_volume == 15_000
    assert options.total_put_volume == 15_000
    assert options.volume_pcr == Decimal("1.0000")
    assert options.atm_strike == Decimal("100")
    assert options.atm_implied_volatility == Decimal("21.0000")
    assert options.top_call_concentrations[0].strike == Decimal("110")
    assert options.top_put_concentrations[0].strike == Decimal("90")
    assert options.max_pain is not None
    assert options.max_pain.decision_eligible is False


def test_positive_change_oi_pcr_uses_same_contract_previous_observations() -> None:
    options = analyze_fno_context(_snapshot(), _raw()).options

    assert options.call_positive_oi_additions == 170
    assert options.put_positive_oi_additions == 120
    assert options.positive_change_oi_pcr == Decimal("0.7059")
    assert options.change_coverage_contracts == 6


def test_missing_option_volume_is_not_zero_filled() -> None:
    raw = _raw()
    rows = list(raw.options)
    index = next(
        index
        for index, item in enumerate(rows)
        if item.trading_date == CURRENT_DATE and item.option_type == OptionType.CALL
    )
    rows[index] = rows[index].model_copy(update={"volume": None})
    raw = raw.model_copy(update={"options": tuple(rows)})

    options = analyze_fno_context(_snapshot(), raw).options
    assert options.total_call_volume is None
    assert options.volume_pcr is None
    assert "option_volume_incomplete" in options.quality_flags


def test_not_eligible_is_distinct_from_missing_data() -> None:
    derivatives = FnoRawSeries(
        underlying_instrument_id=INSTRUMENT.instrument_id,
        eligibility=FnoEligibility.NOT_ELIGIBLE,
        status=DataStatus.UNAVAILABLE,
        provider=ProviderKind.NSE,
        retrieved_at=AS_OF,
        reason="underlying is not in the current NSE F&O universe",
    )
    report = analyze_fno_context(_snapshot(), derivatives)

    assert report.eligibility == FnoEligibility.NOT_ELIGIBLE
    assert report.status == DataStatus.UNAVAILABLE
    assert report.futures.status == DataStatus.UNAVAILABLE
    assert "not in" in report.reason


def test_eligible_but_unavailable_data_preserves_the_different_reason() -> None:
    derivatives = FnoRawSeries(
        underlying_instrument_id=INSTRUMENT.instrument_id,
        eligibility=FnoEligibility.ELIGIBLE,
        status=DataStatus.STALE,
        provider=ProviderKind.NSE,
        retrieved_at=AS_OF,
        reason="latest derivatives download is stale",
    )
    report = analyze_fno_context(_snapshot(), derivatives)
    assert report.eligibility == FnoEligibility.ELIGIBLE
    assert report.status == DataStatus.STALE
    assert "stale" in report.reason


def test_stale_series_with_observations_preserves_last_confirmed_positioning() -> None:
    raw = _raw().model_copy(
        update={"status": DataStatus.STALE, "reason": "latest derivatives download is stale"}
    )
    report = analyze_fno_context(_snapshot(), raw)

    assert report.status == DataStatus.STALE
    assert report.futures.buildup.positioning == FuturesPositioning.LONG_BUILDUP
    assert report.futures.confirmed_date == CURRENT_DATE
    assert report.reason == "latest derivatives download is stale"


def test_underlying_identity_must_match_snapshot() -> None:
    raw = _raw().model_copy(update={"underlying_instrument_id": "NSE_EQ|OTHER"})
    with pytest.raises(ValueError, match="underlying"):
        analyze_fno_context(_snapshot(), raw)


def test_developing_oi_is_preview_only_and_does_not_change_confirmed_context() -> None:
    with_live = analyze_fno_context(_snapshot(), _raw(developing=True))
    confirmed = analyze_fno_context(_snapshot(), _raw())

    assert with_live.futures == confirmed.futures
    assert with_live.options == confirmed.options
    assert with_live.developing_pulse is not None
    assert with_live.developing_pulse.futures is not None
    assert with_live.developing_pulse.futures.decision_eligible is False
    assert with_live.developing_pulse.options is not None
    assert with_live.developing_pulse.options.decision_eligible is False


def test_missing_same_contract_history_does_not_mix_expiries() -> None:
    raw = _raw()
    current_front = next(
        item
        for item in raw.futures
        if item.trading_date == CURRENT_DATE and item.expiry == FRONT_EXPIRY
    )
    remaining = tuple(
        item
        for item in raw.futures
        if item.trading_date == CURRENT_DATE or item.expiry != FRONT_EXPIRY
    )
    raw = raw.model_copy(update={"futures": remaining})
    report = analyze_fno_context(_snapshot(), raw)

    assert report.futures.buildup.contract_id == current_front.contract_id
    assert report.futures.buildup.status == DataStatus.INSUFFICIENT_DATA
    assert report.futures.buildup.positioning == FuturesPositioning.UNAVAILABLE


def test_api_is_deterministic_and_has_no_score_confidence_or_trade_call() -> None:
    canonical = _snapshot()
    raw = _raw()
    first = analyze_fno_context(canonical, raw)
    assert first == analyze_fno_context(canonical, raw)

    response = TestClient(app).post(
        "/api/v1/research-v2/fno-context",
        json={
            "snapshot": canonical.model_dump(mode="json"),
            "derivatives": raw.model_dump(mode="json"),
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-fno-context-1.1.1"
    serialized = str(payload).lower()
    assert "score" not in serialized and "confidence" not in serialized
    assert payload["trade_authorization"] is False


def test_clean_room_fno_context_module_has_no_legacy_import() -> None:
    source = (
        Path(__file__).parents[2] / "app/domains/research_v2/fno_context.py"
    ).read_text(encoding="utf-8")
    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
