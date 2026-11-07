from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import (
    DataStatus,
    MarketTimeframe,
    TIMEFRAME_ORDER,
)
from app.domains.research_v2.market_structure import (
    DevelopingProbeState,
    StructureBreakKind,
    StructureDirection,
    StructureState,
    SwingKind,
    SwingRelation,
    WickBreachKind,
    analyze_market_structure,
    analyze_timeframe_market_structure,
)
from app.main import app
from tests.research_v2.helpers import frame, snapshot


BULLISH_STAIRCASE = [
    100,
    102,
    105,
    103,
    101,
    104,
    108,
    106,
    104,
    108,
    112,
    109,
    107,
    111,
    116,
    113,
    110,
    115,
    120,
    117,
    114,
    119,
    124,
    121,
    118,
    123,
    128,
    125,
    122,
    127,
    132,
    129,
    126,
]

BEARISH_STAIRCASE = [
    132,
    129,
    126,
    129,
    131,
    127,
    123,
    126,
    128,
    124,
    120,
    123,
    125,
    121,
    117,
    120,
    122,
    118,
    114,
    117,
    119,
    115,
    111,
    114,
    116,
    112,
    108,
    111,
    113,
    109,
    105,
    108,
    110,
]

RANGE_SEQUENCE = [100, 102, 105, 102, 99, 102, 105.05, 102, 99.05, 102] * 4


def test_each_timeframe_owns_its_internal_and_external_swings() -> None:
    sequences = {
        MarketTimeframe.MONTHLY: [value * 5 for value in BULLISH_STAIRCASE],
        MarketTimeframe.WEEKLY: [value * 4 for value in BULLISH_STAIRCASE],
        MarketTimeframe.DAILY: [value * 3 for value in BULLISH_STAIRCASE],
        MarketTimeframe.HOURLY: [value * 2 for value in BULLISH_STAIRCASE],
        MarketTimeframe.FIFTEEN_MINUTES: BULLISH_STAIRCASE,
    }

    report = analyze_market_structure(snapshot(sequences))

    assert report.status == "COMPLETE"
    assert tuple(item.timeframe for item in report.timeframes) == TIMEFRAME_ORDER
    all_ids: set[str] = set()
    for assessment in report.timeframes:
        assert assessment.internal is not None
        assert assessment.external is not None
        assert assessment.internal.latest_high is not None
        assert assessment.external.latest_high is not None
        for point in (*assessment.internal.swings, *assessment.external.swings):
            assert point.timeframe == assessment.timeframe
            assert point.swing_id not in all_ids
            all_ids.add(point.swing_id)

    daily = next(item for item in report.timeframes if item.timeframe == "D")
    hourly = next(item for item in report.timeframes if item.timeframe == "1H")
    fifteen = next(item for item in report.timeframes if item.timeframe == "15m")
    assert daily.external.latest_high.price > hourly.external.latest_high.price
    assert hourly.external.latest_high.price > fifteen.external.latest_high.price


def test_bullish_staircase_classifies_hh_hl_and_close_confirmed_bos() -> None:
    result = analyze_timeframe_market_structure(
        frame(MarketTimeframe.DAILY, BULLISH_STAIRCASE, half_range=0.5)
    )

    assert result.status == DataStatus.READY
    assert result.internal is not None
    assert result.external is not None
    for layer in (result.internal, result.external):
        assert layer.state == StructureState.BULLISH
        assert layer.latest_high is not None
        assert layer.latest_high.relation == SwingRelation.HH
        assert layer.latest_low is not None
        assert layer.latest_low.relation == SwingRelation.HL
        assert layer.events
        assert layer.events[-1].kind == StructureBreakKind.BOS
        assert layer.events[-1].direction == StructureDirection.BULLISH
        assert layer.events[-1].actual_close >= layer.events[-1].required_close


def test_bearish_staircase_classifies_lh_ll_and_close_confirmed_bos() -> None:
    result = analyze_timeframe_market_structure(
        frame(MarketTimeframe.WEEKLY, BEARISH_STAIRCASE, half_range=0.5)
    )

    assert result.internal is not None
    assert result.external is not None
    for layer in (result.internal, result.external):
        assert layer.state == StructureState.BEARISH
        assert layer.latest_high is not None
        assert layer.latest_high.relation == SwingRelation.LH
        assert layer.latest_low is not None
        assert layer.latest_low.relation == SwingRelation.LL
        assert layer.events
        assert layer.events[-1].kind == StructureBreakKind.BOS
        assert layer.events[-1].direction == StructureDirection.BEARISH
        assert layer.events[-1].actual_close <= layer.events[-1].required_close


def test_equal_highs_and_lows_are_classified_as_range() -> None:
    result = analyze_timeframe_market_structure(
        frame(MarketTimeframe.HOURLY, RANGE_SEQUENCE, half_range=0.5)
    )

    assert result.internal is not None
    assert result.external is not None
    for layer in (result.internal, result.external):
        assert layer.state == StructureState.RANGE
        assert layer.latest_high is not None
        assert layer.latest_high.relation == SwingRelation.EH
        assert layer.latest_low is not None
        assert layer.latest_low.relation == SwingRelation.EL


def test_internal_pivot_records_origin_and_two_bar_confirmation_separately() -> None:
    closes = [100, 102, 105, 102, 99, 101, 104, 101, 98, 100, 103, 100, 97, 99, 102]
    result = analyze_timeframe_market_structure(
        frame(MarketTimeframe.FIFTEEN_MINUTES, closes, half_range=0.5)
    )

    assert result.internal is not None
    first = result.internal.swings[0]
    assert first.origin_index == 2
    assert first.confirmed_index == 4
    assert first.bars_to_confirm == 2
    assert first.confirmed_at > first.occurred_at
    assert first.origin_candle_id != first.confirmation_candle_id


def test_projected_external_swing_is_never_a_confirmed_decision_point() -> None:
    result = analyze_timeframe_market_structure(
        frame(MarketTimeframe.DAILY, BULLISH_STAIRCASE, half_range=0.5)
    )

    assert result.external is not None
    projected = result.external.projected_external
    assert projected is not None
    assert not projected.decision_eligible
    assert projected.projection_id not in {point.swing_id for point in result.external.swings}
    assert projected.projection_id not in {
        event.broken_swing_id for event in result.external.events
    }


def test_external_layer_filters_minor_internal_swings_with_atr_reversal_rule() -> None:
    closes = [
        100,
        104,
        108,
        104,
        100,
        104,
        106,
        104,
        102,
        108,
        112,
        108,
        104,
        108,
        110,
        108,
        106,
        112,
        116,
        112,
        108,
        112,
        114,
        112,
        110,
        116,
        120,
        116,
        112,
        116,
        118,
        116,
        114,
        120,
        124,
        120,
        116,
    ]

    result = analyze_timeframe_market_structure(
        frame(MarketTimeframe.DAILY, closes, half_range=0.5)
    )

    assert result.internal is not None
    assert result.external is not None
    assert len(result.external.swings) < len(result.internal.swings)
    assert all(
        point.reversal_atr is not None and point.reversal_atr >= Decimal("1.5")
        for point in result.external.swings
    )


def test_wick_beyond_buffer_is_liquidity_evidence_not_structure_break() -> None:
    base = frame(
        MarketTimeframe.DAILY,
        [*BULLISH_STAIRCASE, 126],
        half_range=0.5,
    )
    confirmed = list(base.confirmed_candles)
    confirmed[-1] = confirmed[-1].model_copy(
        update={
            "open": Decimal("126"),
            "high": Decimal("134"),
            "low": Decimal("125.5"),
            "close": Decimal("126"),
        }
    )
    custom = base.model_copy(
        update={
            "confirmed_candles": tuple(confirmed),
            "confirmed_through": confirmed[-1].end_at,
        }
    )

    result = analyze_timeframe_market_structure(custom)

    assert result.internal is not None
    wick = result.internal.wick_breaches[-1]
    assert wick.kind == WickBreachKind.ABOVE_HIGH
    assert wick.wick_price >= wick.buffered_boundary
    assert wick.close < wick.buffered_boundary
    assert not wick.decision_eligible
    assert all(event.event_candle_id != wick.candle_id for event in result.internal.events)


def test_first_opposite_close_break_is_choch_and_records_protected_level() -> None:
    result = analyze_timeframe_market_structure(
        frame(
            MarketTimeframe.DAILY,
            [*BULLISH_STAIRCASE, 120],
            half_range=0.5,
        )
    )

    assert result.internal is not None
    latest = result.internal.latest_event
    assert latest is not None
    assert latest.kind == StructureBreakKind.CHOCH
    assert latest.direction == StructureDirection.BEARISH
    assert latest.protected_swing_id is not None
    assert latest.protected_level is not None
    assert latest.protected_invalidation_close is not None
    assert result.internal.protected_high is not None


def test_developing_candle_only_adds_non_decision_probe() -> None:
    confirmed = analyze_timeframe_market_structure(
        frame(MarketTimeframe.DAILY, BULLISH_STAIRCASE, half_range=0.5)
    )
    live = analyze_timeframe_market_structure(
        frame(
            MarketTimeframe.DAILY,
            BULLISH_STAIRCASE,
            developing_close=140,
            half_range=0.5,
        )
    )

    assert live.internal == confirmed.internal
    assert live.external == confirmed.external
    assert live.developing_probes
    assert all(not probe.decision_eligible for probe in live.developing_probes)
    assert live.developing_probes[0].state == DevelopingProbeState.CLOSE_ABOVE_PENDING


def test_new_listing_uses_available_timeframe_without_inventing_major_history() -> None:
    result = analyze_timeframe_market_structure(
        frame(
            MarketTimeframe.FIFTEEN_MINUTES,
            [100 + (index * 0.2) for index in range(15)],
        )
    )

    assert result.status == DataStatus.READY
    assert result.internal is not None
    assert result.external is not None
    assert result.internal.state == StructureState.INSUFFICIENT_DATA
    assert result.external.state == StructureState.INSUFFICIENT_DATA
    assert result.external.latest_high is None
    assert result.external.latest_low is None


def test_fewer_than_minimum_confirmed_candles_is_explicitly_insufficient() -> None:
    result = analyze_timeframe_market_structure(
        frame(MarketTimeframe.FIFTEEN_MINUTES, [100 + index for index in range(14)])
    )

    assert result.status == DataStatus.INSUFFICIENT_DATA
    assert result.internal is None
    assert result.external is None
    assert result.reason is not None
    assert "15 confirmed candles" in result.reason


def test_report_endpoint_is_deterministic_and_has_no_score_or_confidence() -> None:
    sequences = {timeframe: BULLISH_STAIRCASE for timeframe in TIMEFRAME_ORDER}
    canonical = snapshot(sequences)

    first = analyze_market_structure(canonical)
    second = analyze_market_structure(canonical)
    response = TestClient(app).post(
        "/api/v1/research-v2/market-structure",
        json=canonical.model_dump(mode="json"),
    )

    assert first == second
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-market-structure-1.0.1"
    assert payload["report_id"] == first.report_id
    serialized = str(payload).lower()
    assert "score" not in serialized
    assert "confidence" not in serialized


def test_clean_room_module_does_not_import_inherited_analysis_engines() -> None:
    source = (
        Path(__file__).parents[2] / "app/domains/research_v2/market_structure.py"
    ).read_text(encoding="utf-8")

    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source


def test_swing_retention_cannot_rewrite_confirmed_break_classification():
    from app.domains.research_v2.market_structure import MarketStructureConfig
    values = [100 + i * 0.15 + (0, 3, 6, 2, -2, 1, 5, 0)[i % 8] for i in range(180)]
    canonical = snapshot({timeframe: values for timeframe in TIMEFRAME_ORDER})
    small = analyze_market_structure(canonical, MarketStructureConfig(max_swings_per_layer=10))
    large = analyze_market_structure(canonical, MarketStructureConfig(max_swings_per_layer=500))
    for a,b in zip(small.timeframes, large.timeframes):
        for x,y in ((a.internal,b.internal), (a.external,b.external)):
            assert x.events == y.events
