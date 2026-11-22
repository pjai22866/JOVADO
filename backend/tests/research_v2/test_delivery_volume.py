from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import (
    DataStatus,
    MarketTimeframe,
    ProviderKind,
    TIMEFRAME_ORDER,
)
from app.domains.research_v2.delivery_volume import (
    CoverageTier,
    DeliveryObservation,
    DeliverySeries,
    DeliveryTrend,
    ParticipationRead,
    VolumeActivity,
    VolumeTrend,
    FlowDivergenceKind,
    FlowIndicator,
    _weighted_delivery,
    analyze_delivery_volume,
    analyze_timeframe_volume,
)
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.main import app
from tests.research_v2.helpers import AS_OF, frame, snapshot


def _with_volumes(canonical, timeframe: MarketTimeframe, volumes: list[int], *, last_close: str | None = None):
    frames = []
    for item in canonical.timeframes:
        if item.timeframe != timeframe:
            frames.append(item)
            continue
        candles = list(item.confirmed_candles)
        assert len(candles) == len(volumes)
        candles = [candle.model_copy(update={"volume": volume}) for candle, volume in zip(candles, volumes)]
        if last_close is not None:
            close = Decimal(last_close)
            candles[-1] = candles[-1].model_copy(
                update={
                    "open": candles[-2].close,
                    "close": close,
                    "high": max(candles[-2].close, close) + Decimal("1"),
                    "low": min(candles[-2].close, close) - Decimal("1"),
                }
            )
        frames.append(item.model_copy(update={"confirmed_candles": tuple(candles)}))
    return build_canonical_snapshot(
        instrument=canonical.instrument,
        as_of=canonical.as_of,
        exchange_session_date=canonical.exchange_session_date,
        timeframes=frames,
    )


def _delivery(canonical, percentages: list[float]) -> DeliverySeries:
    daily = canonical.timeframes[TIMEFRAME_ORDER.index(MarketTimeframe.DAILY)]
    assert len(percentages) == len(daily.confirmed_candles)
    observations = []
    for candle, percentage in zip(daily.confirmed_candles, percentages):
        observations.append(
            DeliveryObservation(
                daily_candle_id=candle.candle_id,
                trading_date=candle.trading_date,
                confirmed_at=candle.end_at,
                traded_quantity=candle.volume,
                deliverable_quantity=int(candle.volume * percentage / 100),
                delivery_pct=Decimal(str(percentage)),
                provider=ProviderKind.NSE,
            )
        )
    return DeliverySeries(
        instrument_id=canonical.instrument.instrument_id,
        status=DataStatus.READY,
        retrieved_at=AS_OF,
        observations=tuple(observations),
    )


def test_relative_volume_excludes_current_bar_from_its_baseline() -> None:
    item = frame(MarketTimeframe.DAILY, [100.0] * 25)
    candles = tuple(
        candle.model_copy(update={"volume": 200_000 if index == 24 else 100_000})
        for index, candle in enumerate(item.confirmed_candles)
    )
    result = analyze_timeframe_volume(item.model_copy(update={"confirmed_candles": candles}))

    assert result.average_volume == Decimal("100000.0000")
    assert result.relative_volume == Decimal("2.0000")
    assert result.activity == VolumeActivity.SPIKE
    assert result.coverage_tier == CoverageTier.FULL


def test_short_new_listing_history_is_provisional_not_invented_or_rejected() -> None:
    result = analyze_timeframe_volume(frame(MarketTimeframe.DAILY, [100, 101, 102, 103, 104, 105, 106, 107]))

    assert result.status == DataStatus.READY
    assert result.coverage_tier == CoverageTier.PROVISIONAL
    assert result.baseline_bars == 7
    assert result.trend == VolumeTrend.UNAVAILABLE
    assert result.cmf_21 is None
    assert "provisional_volume_baseline" in result.quality_flags


def test_developing_volume_is_preview_only_and_cannot_change_confirmed_context() -> None:
    item = frame(MarketTimeframe.HOURLY, [100.0] * 25, developing_close=101)
    developing = item.developing_candle.model_copy(update={"volume": 9_000_000})
    with_preview = analyze_timeframe_volume(item.model_copy(update={"developing_candle": developing}))
    without_preview = analyze_timeframe_volume(item.model_copy(update={"developing_candle": None, "completion_ratio": None}))

    assert with_preview.current_volume == without_preview.current_volume
    assert with_preview.relative_volume == without_preview.relative_volume
    assert with_preview.developing_pulse is not None
    assert not with_preview.developing_pulse.decision_eligible


def test_missing_volume_is_reported_as_insufficient_instead_of_zero_filled() -> None:
    item = frame(MarketTimeframe.DAILY, [100.0] * 25)
    candles = list(item.confirmed_candles)
    candles[-3] = candles[-3].model_copy(update={"volume": None})
    result = analyze_timeframe_volume(item.model_copy(update={"confirmed_candles": tuple(candles)}))
    assert result.status == DataStatus.INSUFFICIENT_DATA
    assert "missing" in result.reason


def test_delivery_aggregation_is_quantity_weighted_not_a_simple_percentage_average() -> None:
    canonical = snapshot({timeframe: [100.0] * 6 for timeframe in TIMEFRAME_ORDER})
    daily = canonical.timeframes[2].confirmed_candles
    observations = [
        DeliveryObservation(
            daily_candle_id=daily[0].candle_id,
            trading_date=daily[0].trading_date,
            confirmed_at=daily[0].end_at,
            traded_quantity=100,
            deliverable_quantity=20,
            delivery_pct=Decimal("20"),
        ),
        DeliveryObservation(
            daily_candle_id=daily[1].candle_id,
            trading_date=daily[1].trading_date,
            confirmed_at=daily[1].end_at,
            traded_quantity=900,
            deliverable_quantity=540,
            delivery_pct=Decimal("60"),
        ),
    ]
    traded, deliverable, percentage = _weighted_delivery(observations)
    assert traded == Decimal("1000")
    assert deliverable == Decimal("560")
    assert percentage == Decimal("56")


def test_confirmed_price_obv_divergence_uses_structure_swing_identity() -> None:
    closes = [
        120, 118, 116, 114, 112, 110, 108, 106, 104, 102, 100, 98, 96, 94,
        90, 94, 98, 102, 104, 103, 102, 101, 100, 99, 98, 97, 96, 95, 94, 92,
        89, 93, 95, 96, 97,
    ]
    canonical = snapshot({timeframe: closes for timeframe in TIMEFRAME_ORDER})
    volumes = [100_000] * 15 + [300_000] * 4 + [10_000] * 12 + [200_000] * 4
    canonical = _with_volumes(canonical, MarketTimeframe.DAILY, volumes)
    report = analyze_delivery_volume(canonical)
    divergence = next(
        item
        for item in report.volume_timeframes[2].divergences
        if item.indicator == FlowIndicator.OBV
    )
    assert divergence.kind == FlowDivergenceKind.BULLISH
    assert divergence.previous_index == 14
    assert divergence.current_index == 30
    assert divergence.current_price < divergence.previous_price
    assert divergence.current_indicator > divergence.previous_indicator


def test_delivery_and_volume_combine_into_accumulation_evidence_without_a_score() -> None:
    canonical = snapshot({timeframe: [100.0] * 25 for timeframe in TIMEFRAME_ORDER})
    canonical = _with_volumes(canonical, MarketTimeframe.DAILY, [100_000] * 24 + [200_000], last_close="104")
    delivery = _delivery(canonical, [40.0] * 24 + [60.0])
    report = analyze_delivery_volume(canonical, delivery)

    assert report.delivery.status == DataStatus.READY
    assert report.delivery.relative_delivery == Decimal("1.5000")
    assert report.delivery.participation == ParticipationRead.ACCUMULATION_EVIDENCE
    assert report.delivery.trend == DeliveryTrend.RISING
    assert report.delivery.weekly
    assert not report.trade_authorization


def test_same_participation_with_a_down_close_is_distribution_evidence() -> None:
    canonical = snapshot({timeframe: [100.0] * 25 for timeframe in TIMEFRAME_ORDER})
    canonical = _with_volumes(canonical, MarketTimeframe.DAILY, [100_000] * 24 + [200_000], last_close="96")
    report = analyze_delivery_volume(canonical, _delivery(canonical, [40.0] * 24 + [60.0]))
    assert report.delivery.participation == ParticipationRead.DISTRIBUTION_EVIDENCE


def test_high_turnover_with_low_relative_delivery_is_kept_separate() -> None:
    canonical = snapshot({timeframe: [100.0] * 25 for timeframe in TIMEFRAME_ORDER})
    canonical = _with_volumes(canonical, MarketTimeframe.DAILY, [100_000] * 24 + [200_000], last_close="104")
    report = analyze_delivery_volume(canonical, _delivery(canonical, [50.0] * 24 + [30.0]))
    assert report.delivery.participation == ParticipationRead.TURNOVER_WITHOUT_DELIVERY


def test_delivery_unavailable_does_not_remove_valid_volume_context() -> None:
    canonical = snapshot({timeframe: [100.0] * 25 for timeframe in TIMEFRAME_ORDER})
    report = analyze_delivery_volume(canonical)

    assert report.delivery.status == DataStatus.UNAVAILABLE
    assert all(item.status == DataStatus.READY for item in report.volume_timeframes)
    assert "delivery:unavailable" in report.quality_flags


def test_delivery_quantity_mismatch_is_visible_as_quality_evidence() -> None:
    canonical = snapshot({timeframe: [100.0] * 25 for timeframe in TIMEFRAME_ORDER})
    delivery = _delivery(canonical, [40.0] * 25)
    last = delivery.observations[-1].model_copy(update={"deliverable_quantity": 10, "delivery_pct": Decimal("40")})
    delivery = delivery.model_copy(update={"observations": (*delivery.observations[:-1], last)})
    report = analyze_delivery_volume(canonical, delivery)
    assert any(flag.startswith("delivery_percentage_mismatch:") for flag in report.delivery.quality_flags)


def test_api_is_deterministic_and_never_returns_confidence_or_trade_authorization() -> None:
    canonical = snapshot({timeframe: [100.0] * 25 for timeframe in TIMEFRAME_ORDER})
    delivery = _delivery(canonical, [40.0] * 25)
    first = analyze_delivery_volume(canonical, delivery)
    assert first == analyze_delivery_volume(canonical, delivery)

    response = TestClient(app).post(
        "/api/v1/research-v2/delivery-volume",
        json={"snapshot": canonical.model_dump(mode="json"), "delivery": delivery.model_dump(mode="json")},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "tradon-delivery-volume-1.2.0-weighted-t2t"
    serialized = str(payload).lower()
    assert "score" not in serialized and "confidence" not in serialized
    assert payload["trade_authorization"] is False


def test_clean_room_delivery_volume_module_has_no_legacy_import() -> None:
    source = (
        Path(__file__).parents[2]
        / "app/domains/research_v2/delivery_volume.py"
    ).read_text(encoding="utf-8")
    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source


def test_canonical_delivery_preserves_a_missing_session_instead_of_older_substitution():
    canonical = snapshot({timeframe: [100.0] * 30 for timeframe in TIMEFRAME_ORDER})
    delivery = _delivery(canonical, [40.0] * 30)
    observations = delivery.observations
    delivery = delivery.model_copy(update={"observations": (*observations[:-4], *observations[-3:])})
    report = analyze_delivery_volume(canonical, delivery)
    assert report.delivery.status == DataStatus.INSUFFICIENT_DATA
    assert report.delivery.relative_delivery is None
    assert "delivery_calendar_gap" in report.delivery.quality_flags


def test_canonical_t2t_never_turns_forced_delivery_into_accumulation():
    canonical = snapshot({timeframe: [100.0] * 25 for timeframe in TIMEFRAME_ORDER})
    delivery = _delivery(canonical, [50.0] * 24 + [100.0])
    delivery = delivery.model_copy(update={"settlement_series": "BE", "settlement_as_of": delivery.observations[-1].trading_date})
    report = analyze_delivery_volume(canonical, delivery)
    assert report.delivery.status == DataStatus.UNAVAILABLE
    assert report.delivery.percentage_signal_applicable is False
    assert report.delivery.relative_delivery is None
    assert report.delivery.participation is None
    assert "T2T" in report.delivery.reason
    assert all(item.status == DataStatus.READY for item in report.volume_timeframes)


def test_canonical_settlement_switch_marks_baseline_pending():
    canonical = snapshot({timeframe: [100.0] * 25 for timeframe in TIMEFRAME_ORDER})
    delivery = _delivery(canonical, [50.0] * 25)
    observations = [item.model_copy(update={"settlement_series": "BE" if index == 20 else "EQ"}) for index,item in enumerate(delivery.observations)]
    report = analyze_delivery_volume(canonical, delivery.model_copy(update={"observations": tuple(observations)}))
    assert report.delivery.status == DataStatus.INSUFFICIENT_DATA
    assert report.delivery.relative_delivery is None
