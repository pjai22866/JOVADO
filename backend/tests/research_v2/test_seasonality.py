from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CandleState,
    CanonicalCandle,
    DataStatus,
    MarketTimeframe,
    ProviderKind,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.seasonality import (
    MonthCoverage,
    MonthlyReturnBasis,
    MonthlyReturnObservation,
    OutlierSensitivity,
    SeasonalStability,
    SeasonalTendency,
    SeasonalitySampleTier,
    SeasonalitySeries,
    analyze_seasonality,
)
from app.main import app
from tests.research_v2.helpers import AS_OF, INSTRUMENT, frame, source


IST = ZoneInfo("Asia/Kolkata")


def _snapshot(*, developing_month: float | None = None):
    frames = []
    for timeframe in TIMEFRAME_ORDER:
        if timeframe == MarketTimeframe.MONTHLY and developing_month is not None:
            confirmed = CanonicalCandle(
                candle_id="fixture:M:2026-08",
                timeframe=timeframe,
                state=CandleState.CONFIRMED,
                start_at=datetime(2026, 8, 1, tzinfo=IST),
                end_at=datetime(2026, 9, 1, tzinfo=IST),
                observed_at=AS_OF,
                trading_date=date(2026, 8, 3),
                open=Decimal("90"),
                high=Decimal("102"),
                low=Decimal("89"),
                close=Decimal("100"),
                volume=1_000_000,
                completion_ratio=Decimal("1"),
            )
            developing = CanonicalCandle(
                candle_id="fixture:M:2026-09:developing",
                timeframe=timeframe,
                state=CandleState.DEVELOPING,
                start_at=datetime(2026, 9, 1, tzinfo=IST),
                end_at=datetime(2026, 10, 1, tzinfo=IST),
                observed_at=AS_OF,
                trading_date=date(2026, 9, 1),
                open=Decimal("100"),
                high=Decimal(str(max(100, developing_month) + 1)),
                low=Decimal(str(min(100, developing_month) - 1)),
                close=Decimal(str(developing_month)),
                volume=400_000,
                completion_ratio=Decimal("0.35"),
            )
            frames.append(
                TimeframeSnapshot(
                    timeframe=timeframe,
                    status=DataStatus.READY,
                    source=source(timeframe),
                    confirmed_candles=(confirmed,),
                    confirmed_through=confirmed.end_at,
                    developing_candle=developing,
                    completion_ratio=developing.completion_ratio,
                    sessions_elapsed=6,
                    expected_sessions=21,
                )
            )
        elif timeframe == MarketTimeframe.MONTHLY:
            frames.append(frame(timeframe, [90.0, 100.0]))
        else:
            frames.append(frame(timeframe, [100.0] * 10))
    from app.domains.research_v2.snapshot import build_canonical_snapshot

    return build_canonical_snapshot(
        instrument=INSTRUMENT,
        as_of=AS_OF,
        exchange_session_date=AS_OF.date(),
        timeframes=tuple(frames),
    )


def _observation(
    year: int,
    month: int,
    value: float,
    *,
    state: CandleState = CandleState.CONFIRMED,
    coverage: MonthCoverage = MonthCoverage.FULL_TRADING_MONTH,
    observed_at: datetime | None = None,
    completion: Decimal | None = None,
) -> MonthlyReturnObservation:
    if observed_at is None:
        observed_at = datetime(year, month, 28, 18, 0, tzinfo=IST)
    return MonthlyReturnObservation(
        year=year,
        month=month,
        return_pct=Decimal(str(value)),
        state=state,
        observed_at=observed_at,
        completion_ratio=Decimal("1") if state == CandleState.CONFIRMED else completion or Decimal("0.4"),
        first_session_date=date(year, month, 2),
        last_session_date=date(year, month, 28) if state == CandleState.CONFIRMED else None,
        coverage=coverage,
    )


def _series(observations, **updates) -> SeasonalitySeries:
    values = sorted(observations, key=lambda item: (item.year, item.month, item.state.value))
    payload = dict(
        instrument_id=INSTRUMENT.instrument_id,
        status=DataStatus.READY,
        provider=ProviderKind.IMPORTED,
        retrieved_at=AS_OF,
        adjustment_mode=AdjustmentMode.SPLIT_ADJUSTED,
        return_basis=MonthlyReturnBasis.PREVIOUS_MONTH_CLOSE_TO_MONTH_END_CLOSE,
        observations=tuple(values),
    )
    payload.update(updates)
    return SeasonalitySeries(**payload)


def test_same_calendar_month_profile_has_robust_and_classic_statistics() -> None:
    values = [1, 2, 3, 4, 5, 6, 7, 8]
    report = analyze_seasonality(
        _snapshot(),
        _series([_observation(2018 + index, 9, value) for index, value in enumerate(values)]),
    )
    profile = report.current_month_profile

    assert profile.sample_tier == SeasonalitySampleTier.ESTABLISHED
    assert profile.mean_return_pct == Decimal("4.5000")
    assert profile.median_return_pct == Decimal("4.5000")
    assert profile.lower_quartile_pct == Decimal("2.7500")
    assert profile.upper_quartile_pct == Decimal("6.2500")
    assert profile.interquartile_range_pct == Decimal("3.5000")
    assert profile.positive_frequency_pct == Decimal("100.0000")
    assert profile.tendency == SeasonalTendency.POSITIVE_TENDENCY
    assert profile.stability == SeasonalStability.CONSISTENT


def test_negative_and_mixed_tendencies_are_rule_based_not_scored() -> None:
    negative = analyze_seasonality(
        _snapshot(),
        _series([_observation(2016 + i, 9, value) for i, value in enumerate([-1, -2, -3, -4, -1, -2, -3, -4])]),
    )
    mixed = analyze_seasonality(
        _snapshot(),
        _series([_observation(2016 + i, 9, value) for i, value in enumerate([-3, 3, -2, 2, -1, 1, -4, 4])]),
    )

    assert negative.current_month_profile.tendency == SeasonalTendency.NEGATIVE_TENDENCY
    assert mixed.current_month_profile.tendency == SeasonalTendency.MIXED


def test_small_sample_is_visible_but_not_classified_as_a_tendency() -> None:
    report = analyze_seasonality(
        _snapshot(),
        _series([_observation(2022 + i, 9, 5) for i in range(4)]),
    )

    assert report.status == DataStatus.INSUFFICIENT_DATA
    assert report.current_month_profile.sample_size == 4
    assert report.current_month_profile.tendency == SeasonalTendency.INSUFFICIENT_DATA
    assert report.current_month_profile.status == DataStatus.INSUFFICIENT_DATA


def test_recent_direction_change_is_exposed_separately() -> None:
    values = [4, 3, 5, 4, 3, -2, -3, -4]
    report = analyze_seasonality(
        _snapshot(),
        _series([_observation(2018 + i, 9, value) for i, value in enumerate(values)]),
    )

    assert report.current_month_profile.stability == SeasonalStability.RECENTLY_SHIFTED
    assert report.current_month_profile.recent_median_return_pct == Decimal("-3.0000")


def test_tukey_outlier_and_mean_median_sensitivity_are_explicit() -> None:
    values = [1, 1, 1, 1, 1, 1, 1, 20]
    report = analyze_seasonality(
        _snapshot(),
        _series([_observation(2018 + i, 9, value) for i, value in enumerate(values)]),
    )

    profile = report.current_month_profile
    assert profile.outlier_years == (2025,)
    assert profile.outlier_sensitivity == OutlierSensitivity.MATERIAL
    assert profile.mean_return_pct != profile.median_return_pct


def test_partial_listing_month_and_future_known_rows_are_excluded() -> None:
    observations = [_observation(2018 + i, 9, 2) for i in range(8)]
    observations.append(_observation(2017, 9, 99, coverage=MonthCoverage.PARTIAL_LISTING_MONTH))
    observations.append(_observation(2027, 9, 99, observed_at=datetime(2027, 9, 28, tzinfo=IST)))
    report = analyze_seasonality(_snapshot(), _series(observations))

    assert report.current_month_profile.sample_size == 8
    assert "partial_listing_month_excluded" in report.quality_flags
    assert "observation_after_snapshot_as_of_excluded" in report.quality_flags


def test_current_forming_month_is_preview_only_and_never_enters_history() -> None:
    confirmed = [_observation(2018 + i, 9, 2) for i in range(8)]
    developing = _observation(
        2026,
        9,
        7.5,
        state=CandleState.DEVELOPING,
        observed_at=AS_OF,
        completion=Decimal("0.35"),
    )
    report = analyze_seasonality(_snapshot(developing_month=110), _series(confirmed + [developing]))

    assert report.current_month_profile.sample_size == 8
    assert report.developing_preview is not None
    assert report.developing_preview.return_pct == Decimal("7.5")
    assert report.developing_preview.decision_eligible is False
    assert "developing_observation_excluded_from_history" in report.quality_flags


def test_snapshot_monthly_candle_can_supply_preview_without_changing_history() -> None:
    observations = [_observation(2018 + i, 9, 2) for i in range(8)]
    history = _series(observations, adjustment_mode=AdjustmentMode.RAW)
    report = analyze_seasonality(_snapshot(developing_month=110), history)

    assert report.developing_preview is not None
    assert report.developing_preview.source == "canonical_monthly_developing_candle"
    assert report.developing_preview.return_pct == Decimal("10.0000")
    assert report.historical_observations_used == 8


def test_first_and_last_trading_session_need_not_be_calendar_boundaries() -> None:
    observation = MonthlyReturnObservation(
        year=2025,
        month=6,
        return_pct=Decimal("2.5"),
        state=CandleState.CONFIRMED,
        observed_at=datetime(2025, 6, 30, 18, tzinfo=IST),
        completion_ratio=Decimal("1"),
        first_session_date=date(2025, 6, 2),
        last_session_date=date(2025, 6, 30),
        coverage=MonthCoverage.FULL_TRADING_MONTH,
    )
    assert observation.first_session_date.day == 2


def test_unavailable_history_stays_unavailable_without_zero_filling() -> None:
    history = SeasonalitySeries(
        instrument_id=INSTRUMENT.instrument_id,
        status=DataStatus.UNAVAILABLE,
        provider=ProviderKind.IMPORTED,
        retrieved_at=AS_OF,
        return_basis=MonthlyReturnBasis.PREVIOUS_MONTH_CLOSE_TO_MONTH_END_CLOSE,
        reason="monthly-return history is not loaded",
    )
    report = analyze_seasonality(_snapshot(), history)

    assert report.status == DataStatus.UNAVAILABLE
    assert report.current_month_profile.mean_return_pct is None
    assert report.reason == "monthly-return history is not loaded"


def test_instrument_identity_must_match_snapshot() -> None:
    history = _series([_observation(2018 + i, 9, 2) for i in range(8)]).model_copy(
        update={"instrument_id": "NSE_EQ|OTHER"}
    )
    with pytest.raises(ValueError, match="match"):
        analyze_seasonality(_snapshot(), history)


def test_api_is_deterministic_and_has_no_score_confidence_or_trade_call() -> None:
    canonical = _snapshot()
    history = _series([_observation(2018 + i, 9, 2) for i in range(8)])
    first = analyze_seasonality(canonical, history)
    assert first == analyze_seasonality(canonical, history)

    response = TestClient(app).post(
        "/api/v1/research-v2/seasonality",
        json={
            "snapshot": canonical.model_dump(mode="json"),
            "history": history.model_dump(mode="json"),
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-seasonality-1.0.0"
    serialized = str(payload).lower()
    assert "score" not in serialized and "confidence" not in serialized
    assert payload["trade_authorization"] is False


def test_clean_room_seasonality_module_has_no_legacy_import() -> None:
    source = (
        Path(__file__).parents[2] / "app/domains/research_v2/seasonality.py"
    ).read_text(encoding="utf-8")
    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
