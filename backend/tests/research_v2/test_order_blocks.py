from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import MarketTimeframe, TIMEFRAME_ORDER
from app.domains.research_v2.fair_value_gaps import (
    FvgDirection,
    FvgQualification,
    analyze_timeframe_fair_value_gaps,
)
from app.domains.research_v2.market_structure import analyze_market_structure
from app.domains.research_v2.order_blocks import (
    DEFAULT_ORDER_BLOCK_CONFIG,
    LiveOrderBlockState,
    OrderBlockDirection,
    OrderBlockLifecycle,
    OrderBlockValidation,
    _linked_fvgs,
    _live_probe,
    _reaction_and_state,
    analyze_order_blocks,
)
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.main import app
from tests.research_v2.helpers import frame, snapshot


BULLISH = [100, 102, 105, 103, 101, 104, 108, 106, 104, 108, 112, 109, 107, 111, 116, 113, 110, 115, 120, 117, 114, 119, 124, 121, 118, 123, 128, 125, 122, 127, 132, 129, 126]
BEARISH = [132, 129, 126, 129, 131, 127, 123, 126, 128, 124, 120, 123, 125, 121, 117, 120, 122, 118, 114, 117, 119, 115, 111, 114, 116, 112, 108, 111, 113, 109, 105, 108, 110]


def _directional_snapshot(values: list[float], *, bearish: bool = False):
    base = snapshot({timeframe: values for timeframe in TIMEFRAME_ORDER})
    frames = []
    for item in base.timeframes:
        if bearish:
            candles = tuple(candle.model_copy(update={"open": candle.close - Decimal("0.2"), "high": candle.close + Decimal("1"), "low": candle.close - Decimal("0.2")}) for candle in item.confirmed_candles)
        else:
            candles = tuple(candle.model_copy(update={"open": candle.close + Decimal("0.2"), "high": candle.close + Decimal("0.2"), "low": candle.close - Decimal("1")}) for candle in item.confirmed_candles)
        frames.append(item.model_copy(update={"confirmed_candles": candles}))
    return build_canonical_snapshot(instrument=base.instrument, as_of=base.as_of, exchange_session_date=base.exchange_session_date, timeframes=frames)


def test_each_timeframe_builds_only_its_own_order_blocks() -> None:
    report = analyze_order_blocks(_directional_snapshot(BULLISH))

    assert tuple(item.timeframe for item in report.timeframes) == TIMEFRAME_ORDER
    identifiers: set[str] = set()
    for item in report.timeframes:
        assert item.blocks
        for block in item.blocks:
            assert block.timeframe == item.timeframe
            assert block.block_id not in identifiers
            identifiers.add(block.block_id)


def test_bullish_block_requires_confirmed_close_above_previous_swing() -> None:
    canonical = _directional_snapshot(BULLISH)
    report = analyze_order_blocks(canonical)
    block = next(block for block in report.timeframes[2].blocks if block.direction == OrderBlockDirection.BULLISH)
    candle = canonical.timeframes[2].confirmed_candles[block.origin_index]

    assert candle.close < candle.open
    assert block.actual_break_close >= block.required_break_close
    assert block.actual_break_close > block.broken_level
    assert block.displacement_confirmed
    assert block.validation in {OrderBlockValidation.DISPLACEMENT_CONFIRMED, OrderBlockValidation.FVG_BACKED, OrderBlockValidation.LIQUIDITY_BACKED, OrderBlockValidation.FVG_AND_LIQUIDITY_BACKED}


def test_bearish_block_is_exact_mirror() -> None:
    canonical = _directional_snapshot(BEARISH, bearish=True)
    report = analyze_order_blocks(canonical)
    block = next(block for block in report.timeframes[1].blocks if block.direction == OrderBlockDirection.BEARISH)
    candle = canonical.timeframes[1].confirmed_candles[block.origin_index]

    assert candle.close > candle.open
    assert block.actual_break_close <= block.required_break_close
    assert block.actual_break_close < block.broken_level
    assert block.distal == block.full_upper


def test_doji_only_history_does_not_invent_order_block_origin() -> None:
    canonical = snapshot({timeframe: BULLISH for timeframe in TIMEFRAME_ORDER})
    report = analyze_order_blocks(canonical)
    assert all(not item.blocks for item in report.timeframes)


def test_displacement_qualified_fvg_links_only_in_same_direction_and_window() -> None:
    item = frame(MarketTimeframe.HOURLY, [100.0] * 20, half_range=0.5)
    candles = list(item.confirmed_candles)
    candles[14] = candles[14].model_copy(update={"high": Decimal("100.5"), "low": Decimal("99.5")})
    candles[15] = candles[15].model_copy(update={"open": Decimal("100"), "high": Decimal("104.2"), "low": Decimal("99.8"), "close": Decimal("104")})
    candles[16] = candles[16].model_copy(update={"open": Decimal("104"), "high": Decimal("105"), "low": Decimal("102"), "close": Decimal("104")})
    for index in range(17, len(candles)):
        candles[index] = candles[index].model_copy(update={"open": Decimal("104"), "high": Decimal("104.5"), "low": Decimal("103.5"), "close": Decimal("104")})
    gaps = analyze_timeframe_fair_value_gaps(item.model_copy(update={"confirmed_candles": tuple(candles)})).gaps
    gap = next(gap for gap in gaps if gap.third_index == 16)

    assert gap.direction == FvgDirection.BULLISH
    assert gap.qualification == FvgQualification.DISPLACEMENT_QUALIFIED
    assert _linked_fvgs(OrderBlockDirection.BULLISH, 14, 16, list(gaps)) == [gap]
    assert _linked_fvgs(OrderBlockDirection.BEARISH, 14, 16, list(gaps)) == []


def test_retest_reaction_and_invalidation_are_distinct_states() -> None:
    item = frame(MarketTimeframe.HOURLY, [105.0] * 15, half_range=0.5)
    candles = list(item.confirmed_candles)
    candles[6] = candles[6].model_copy(update={"open": Decimal("102"), "high": Decimal("103"), "low": Decimal("101"), "close": Decimal("102")})
    candles[7] = candles[7].model_copy(update={"open": Decimal("102"), "high": Decimal("106"), "low": Decimal("102"), "close": Decimal("105")})
    item = item.model_copy(update={"confirmed_candles": tuple(candles)})
    lifecycle, reaction, invalidated = _reaction_and_state(OrderBlockDirection.BULLISH, 100, 102, 99.7, 5, item, [2.0] * 15, DEFAULT_ORDER_BLOCK_CONFIG)
    assert lifecycle == OrderBlockLifecycle.STRONG_REACTION
    assert reaction is not None and reaction.favorable_excursion_atr >= Decimal("1.50")
    assert invalidated is None

    candles[6] = candles[6].model_copy(update={"open": Decimal("100"), "high": Decimal("100.5"), "low": Decimal("98.5"), "close": Decimal("99")})
    invalid_item = item.model_copy(update={"confirmed_candles": tuple(candles)})
    lifecycle, reaction, invalidated = _reaction_and_state(OrderBlockDirection.BULLISH, 100, 102, 99.7, 5, invalid_item, [2.0] * 15, DEFAULT_ORDER_BLOCK_CONFIG)
    assert lifecycle == OrderBlockLifecycle.INVALIDATED
    assert reaction is None and invalidated == candles[6].end_at


def test_developing_block_touch_is_preview_only() -> None:
    item = frame(MarketTimeframe.FIFTEEN_MINUTES, [105.0] * 15, developing_close=101, half_range=0.5)
    probe = _live_probe("b" * 64, OrderBlockDirection.BULLISH, 100, 102, 99.5, item)
    assert probe is not None
    assert probe.state in {LiveOrderBlockState.TOUCH_PENDING, LiveOrderBlockState.MIDPOINT_PENDING}
    assert not probe.decision_eligible


def test_mismatched_dependency_is_rejected() -> None:
    first = _directional_snapshot(BULLISH)
    second = _directional_snapshot([value + 10 for value in BULLISH])
    with pytest.raises(ValueError):
        analyze_order_blocks(first, structure=analyze_market_structure(second))


def test_api_is_deterministic_and_has_no_score_or_trade_signal() -> None:
    canonical = _directional_snapshot(BULLISH)
    first = analyze_order_blocks(canonical)
    assert first == analyze_order_blocks(canonical)
    response = TestClient(app).post("/api/v1/research-v2/order-blocks", json=canonical.model_dump(mode="json"))
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-order-blocks-1.0.1"
    assert payload["trade_authorization"] is False
    serialized = str(payload).lower()
    assert "score" not in serialized and "confidence" not in serialized


def test_clean_room_order_block_module_has_no_legacy_import() -> None:
    source = (Path(__file__).parents[2] / "app/domains/research_v2/order_blocks.py").read_text(encoding="utf-8")
    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source


def test_incomplete_reaction_window_does_not_release_grade_or_use_touch_wick():
    item = frame(MarketTimeframe.HOURLY, [105.0]*8, half_range=0.5)
    bars = list(item.confirmed_candles)
    bars[6] = bars[6].model_copy(update={"open":Decimal("102"), "high":Decimal("120"), "low":Decimal("101"), "close":Decimal("102")})
    item = item.model_copy(update={"confirmed_candles":tuple(bars)})
    state, reaction, _ = _reaction_and_state(OrderBlockDirection.BULLISH,100,102,99.7,5,item,[2.0]*8,DEFAULT_ORDER_BLOCK_CONFIG)
    assert state == OrderBlockLifecycle.MIDPOINT_REACHED
    assert reaction.outcome_at is None
    assert reaction.favorable_excursion_atr == 0
