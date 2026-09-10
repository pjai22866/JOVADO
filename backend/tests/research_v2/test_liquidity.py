from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import MarketTimeframe, TIMEFRAME_ORDER
from app.domains.research_v2.liquidity import (
    DEFAULT_LIQUIDITY_CONFIG,
    LiveSweepState,
    LiquiditySide,
    PenetrationClass,
    PoolKind,
    PoolLifecycle,
    ReclaimKind,
    SweepDirection,
    _detect_event,
    analyze_liquidity,
)
from app.domains.research_v2.market_structure import analyze_market_structure
from app.domains.research_v2.support_resistance import analyze_support_resistance
from app.main import app
from tests.research_v2.helpers import frame, snapshot


BULLISH = [
    100, 102, 105, 103, 101, 104, 108, 106, 104, 108, 112,
    109, 107, 111, 116, 113, 110, 115, 120, 117, 114, 119,
    124, 121, 118, 123, 128, 125, 122, 127, 132, 129, 126,
]
RANGE = [100, 102, 105, 102, 99, 102, 105.05, 102, 99.05, 102] * 4


def _custom_frame(closes: list[float], changes: dict[int, dict[str, Decimal]]):
    base = frame(MarketTimeframe.HOURLY, closes, half_range=0.4)
    candles = list(base.confirmed_candles)
    for index, update in changes.items():
        candles[index] = candles[index].model_copy(update=update)
    return base.model_copy(update={"confirmed_candles": tuple(candles)})


def test_each_timeframe_owns_its_pools_and_sources() -> None:
    report = analyze_liquidity(snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER}))

    assert report.status == "COMPLETE"
    assert tuple(item.timeframe for item in report.timeframes) == TIMEFRAME_ORDER
    ids: set[str] = set()
    for item in report.timeframes:
        assert item.pools
        for pool in item.pools:
            assert pool.timeframe == item.timeframe
            assert pool.pool_id not in ids
            ids.add(pool.pool_id)
            assert all(source.timeframe == item.timeframe for source in pool.sources)


def test_equal_highs_and_lows_create_grouped_liquidity_pools() -> None:
    report = analyze_liquidity(snapshot({tf: RANGE for tf in TIMEFRAME_ORDER}))

    daily = report.timeframes[2]
    assert any(pool.kind == PoolKind.EQUAL_HIGHS and len(pool.sources) >= 2 for pool in daily.pools)
    assert any(pool.kind == PoolKind.EQUAL_LOWS and len(pool.sources) >= 2 for pool in daily.pools)


def test_same_candle_sellside_sweep_reclaims_and_follows_through() -> None:
    test_frame = _custom_frame(
        [105, 101.5, 103.2, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115],
        {1: {"open": Decimal("100"), "high": Decimal("102"), "low": Decimal("98"), "close": Decimal("101.5")}},
    )

    event = _detect_event("a" * 64, LiquiditySide.SELL_SIDE, 100, 100, 0, test_frame, [2.0] * 15, [], DEFAULT_LIQUIDITY_CONFIG)

    assert event is not None
    assert event.direction == SweepDirection.BULLISH
    assert event.reclaim_kind == ReclaimKind.SAME_CANDLE
    assert event.lifecycle == PoolLifecycle.FOLLOW_THROUGH
    assert event.follow_through_atr >= Decimal("0.75")
    assert not event.decision_eligible


def test_multi_candle_reclaim_records_exact_delay() -> None:
    test_frame = _custom_frame(
        [105, 99, 100.5, 100.8, 100.9, 101, 101.1, 101.2, 101.3, 101.4, 101.5, 101.6, 101.7, 101.8, 101.9],
        {1: {"open": Decimal("100"), "high": Decimal("100.2"), "low": Decimal("98"), "close": Decimal("99")}},
    )

    event = _detect_event("b" * 64, LiquiditySide.SELL_SIDE, 100, 100, 0, test_frame, [2.0] * 15, [], DEFAULT_LIQUIDITY_CONFIG)

    assert event is not None
    assert event.reclaim_kind == ReclaimKind.MULTI_CANDLE
    assert event.reclaim_delay_bars == 1
    assert event.reclaim_candle_id == test_frame.confirmed_candles[2].candle_id
    assert event.reclaimed_at == test_frame.confirmed_candles[2].end_at


def test_close_through_level_without_reclaim_is_accepted_break() -> None:
    test_frame = _custom_frame(
        [105, 98, 97, 96, 95, 94, 93, 92, 91, 90, 89, 88, 87, 86, 85],
        {1: {"open": Decimal("100"), "high": Decimal("100.2"), "low": Decimal("97.5"), "close": Decimal("98")}},
    )

    event = _detect_event("c" * 64, LiquiditySide.SELL_SIDE, 100, 100, 0, test_frame, [2.0] * 15, [], DEFAULT_LIQUIDITY_CONFIG)

    assert event is not None
    assert event.reclaim_kind == ReclaimKind.NONE
    assert event.lifecycle == PoolLifecycle.ACCEPTED_BREAK
    assert event.accepted_break_at is not None


def test_elapsed_reclaim_window_is_not_left_permanently_pending() -> None:
    test_frame = _custom_frame(
        [105, 99.8, 99.8, 99.8, 99.8, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114],
        {1: {"open": Decimal("100"), "high": Decimal("100.2"), "low": Decimal("99.5"), "close": Decimal("99.8")}},
    )

    event = _detect_event("f" * 64, LiquiditySide.SELL_SIDE, 100, 100, 0, test_frame, [2.0] * 15, [], DEFAULT_LIQUIDITY_CONFIG)

    assert event is not None
    assert event.reclaim_kind == ReclaimKind.NONE
    assert event.lifecycle == PoolLifecycle.EXPIRED_NO_RECLAIM


def test_reclaim_then_close_beyond_sweep_extreme_is_failed_reclaim() -> None:
    test_frame = _custom_frame(
        [105, 100.5, 97, 96, 95, 94, 93, 92, 91, 90, 89, 88, 87, 86, 85],
        {1: {"open": Decimal("100"), "high": Decimal("101"), "low": Decimal("98"), "close": Decimal("100.5")}},
    )

    event = _detect_event("d" * 64, LiquiditySide.SELL_SIDE, 100, 100, 0, test_frame, [2.0] * 15, [], DEFAULT_LIQUIDITY_CONFIG)

    assert event is not None
    assert event.reclaim_kind == ReclaimKind.SAME_CANDLE
    assert event.lifecycle == PoolLifecycle.FAILED_RECLAIM
    assert event.invalidation_close == Decimal("97.9000")
    assert event.invalidated_at == test_frame.confirmed_candles[2].end_at


def test_buyside_sweep_is_mirrored_bearish_reclaim() -> None:
    test_frame = _custom_frame(
        [95, 98.5, 96.5, 95, 94, 93, 92, 91, 90, 89, 88, 87, 86, 85, 84],
        {1: {"open": Decimal("100"), "high": Decimal("102"), "low": Decimal("98"), "close": Decimal("98.5")}},
    )

    event = _detect_event("e" * 64, LiquiditySide.BUY_SIDE, 100, 100, 0, test_frame, [2.0] * 15, [], DEFAULT_LIQUIDITY_CONFIG)

    assert event is not None
    assert event.direction == SweepDirection.BEARISH
    assert event.reclaim_kind == ReclaimKind.SAME_CANDLE
    assert event.penetration_class == PenetrationClass.DEEP


def test_pool_event_links_matching_support_resistance_context() -> None:
    report = analyze_liquidity(snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER}))
    events = [pool.event for item in report.timeframes for pool in item.pools if pool.event]

    assert events
    assert any(event.context_zone_ids for event in events)
    assert all(event.context_timeframes for event in events if event.context_zone_ids)


def test_developing_penetration_is_preview_only() -> None:
    canonical = snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER})
    changed = list(canonical.timeframes)
    changed[-1] = frame(MarketTimeframe.FIFTEEN_MINUTES, BULLISH, developing_close=140)
    live = analyze_liquidity(canonical.model_copy(update={"timeframes": tuple(changed)}))

    probes = [pool.live_probe for pool in live.timeframes[-1].pools if pool.live_probe]
    assert probes
    assert any(probe.state in {LiveSweepState.PENETRATING, LiveSweepState.RECLAIM_CLOSE_PENDING} for probe in probes)
    assert all(not probe.decision_eligible for probe in probes)


def test_report_exposes_latest_sweeps_with_exact_dates() -> None:
    report = analyze_liquidity(snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER}))

    assert report.latest_bearish_sweep is not None
    event = report.latest_bearish_sweep
    assert event.swept_at is not None
    assert event.sweep_candle_id
    assert event.sweep_index >= 0
    if event.reclaim_kind != ReclaimKind.NONE:
        assert event.reclaimed_at is not None
        assert event.reclaim_delay_bars is not None


def test_mismatched_dependency_reports_are_rejected() -> None:
    first = snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER})
    second = snapshot({tf: [value + 10 for value in BULLISH] for tf in TIMEFRAME_ORDER})
    second_structure = analyze_market_structure(second)
    second_levels = analyze_support_resistance(second, structure=second_structure)

    with pytest.raises(ValueError, match="must belong"):
        analyze_liquidity(first, structure=second_structure, levels=second_levels)


def test_api_is_deterministic_and_has_no_score_confidence_or_trade_signal() -> None:
    canonical = snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER})
    first, second = analyze_liquidity(canonical), analyze_liquidity(canonical)
    response = TestClient(app).post("/api/v1/research-v2/liquidity", json=canonical.model_dump(mode="json"))

    assert first == second
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-liquidity-1.0.0"
    assert payload["report_id"] == first.report_id
    serialized = str(payload).lower()
    assert "score" not in serialized
    assert "confidence" not in serialized
    assert "buy_signal" not in serialized
    assert "sell_signal" not in serialized


def test_clean_room_module_does_not_import_legacy_engines() -> None:
    source = (Path(__file__).parents[2] / "app/domains/research_v2/liquidity.py").read_text(encoding="utf-8")

    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
