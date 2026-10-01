from __future__ import annotations

from decimal import Decimal
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.main import app

from app.domains.research_v2.chart_patterns import (
    ChartPatternDirection,
    ChartPatternKind,
    ChartPatternState,
    analyze_chart_patterns,
    analyze_timeframe_chart_patterns,
)
from app.domains.research_v2.contracts import CandleState, MarketTimeframe, TIMEFRAME_ORDER
from app.domains.research_v2.market_structure import (
    SwingKind,
    SwingLayer,
    SwingPoint,
    SwingRelation,
    analyze_market_structure,
    analyze_timeframe_market_structure,
)
from tests.research_v2.helpers import frame, snapshot


def _swing(item, *, index: int, kind: SwingKind, price: str) -> SwingPoint:
    candle = item.confirmed_candles[index]
    swing_id = sha256(f"{item.timeframe}:{index}:{kind}:{price}".encode()).hexdigest()
    return SwingPoint(
        swing_id=swing_id,
        timeframe=item.timeframe,
        layer=SwingLayer.EXTERNAL,
        kind=kind,
        relation=SwingRelation.UNCLASSIFIED,
        origin_index=index,
        confirmed_index=index,
        origin_candle_id=candle.candle_id,
        confirmation_candle_id=candle.candle_id,
        occurred_at=candle.end_at,
        confirmed_at=candle.end_at,
        price=Decimal(price),
        atr14=Decimal("2"),
        reversal_atr=Decimal("2"),
        bars_to_confirm=0,
    )


def _structure_with_external_swings(item, swings: list[SwingPoint]):
    assessed = analyze_timeframe_market_structure(item)
    assert assessed.external is not None
    return assessed.model_copy(
        update={
            "external": assessed.external.model_copy(
                update={"swings": tuple(swings)}
            )
        }
    )


def _frame_with_latest_close(close: str):
    item = frame(MarketTimeframe.DAILY, [100.0] * 30, half_range=1.0)
    candles = list(item.confirmed_candles)
    candles[-1] = candles[-1].model_copy(
        update={
            "open": Decimal(close),
            "high": Decimal(close) + Decimal("1"),
            "low": Decimal(close) - Decimal("1"),
            "close": Decimal(close),
        }
    )
    return item.model_copy(
        update={
            "confirmed_candles": tuple(candles),
            "confirmed_through": candles[-1].end_at,
        }
    )


def _with_price(item, index: int, close: str):
    candles = list(item.confirmed_candles)
    candles[index] = candles[index].model_copy(
        update={
            "open": Decimal(close),
            "high": Decimal(close) + Decimal("1"),
            "low": Decimal(close) - Decimal("1"),
            "close": Decimal(close),
        }
    )
    return item.model_copy(update={"confirmed_candles": tuple(candles), "confirmed_through": candles[-1].end_at})


def _with_developing_close(item, close: str):
    latest = item.confirmed_candles[-1]
    developing = latest.model_copy(
        update={
            "candle_id": f"{latest.candle_id}:developing",
            "state": CandleState.DEVELOPING,
            "start_at": latest.end_at,
            "end_at": latest.end_at + (latest.end_at - latest.start_at),
            "observed_at": latest.end_at,
            "open": latest.close,
            "high": max(latest.close, Decimal(close)) + Decimal("1"),
            "low": min(latest.close, Decimal(close)) - Decimal("1"),
            "close": Decimal(close),
            "completion_ratio": Decimal("0.50"),
        }
    )
    return item.model_copy(update={"developing_candle": developing, "completion_ratio": Decimal("0.50")})


def test_double_bottom_uses_confirmed_structure_swings_and_requires_close_above_neckline() -> None:
    item = _frame_with_latest_close("112")
    structure = _structure_with_external_swings(
        item,
        [
            _swing(item, index=8, kind=SwingKind.LOW, price="100"),
            _swing(item, index=12, kind=SwingKind.HIGH, price="110"),
            _swing(item, index=16, kind=SwingKind.LOW, price="100.4"),
        ],
    )

    result = analyze_timeframe_chart_patterns(item, structure)
    pattern = next(item for item in result.patterns if item.kind == ChartPatternKind.DOUBLE_BOTTOM)

    assert pattern.state == ChartPatternState.CONFIRMED
    assert pattern.breakout_direction == ChartPatternDirection.BULLISH
    assert pattern.breakout_above > Decimal("110")
    assert pattern.projection_target is not None
    assert all("developing" not in candle_id for candle_id in pattern.pivot_candle_ids)
    assert pattern.decision_eligible is False


def test_falling_wedge_uses_atr_relative_boundaries_and_confirms_only_on_close() -> None:
    item = _frame_with_latest_close("105")
    structure = _structure_with_external_swings(
        item,
        [
            _swing(item, index=15, kind=SwingKind.HIGH, price="120"),
            _swing(item, index=17, kind=SwingKind.LOW, price="100"),
            _swing(item, index=22, kind=SwingKind.HIGH, price="110"),
            _swing(item, index=24, kind=SwingKind.LOW, price="98"),
        ],
    )

    result = analyze_timeframe_chart_patterns(item, structure)
    pattern = next(item for item in result.patterns if item.kind == ChartPatternKind.FALLING_WEDGE)

    assert pattern.expected_direction == ChartPatternDirection.BULLISH
    assert pattern.state == ChartPatternState.CONFIRMED
    assert pattern.breakout_direction == ChartPatternDirection.BULLISH
    assert "confirmed JOVADO swing points" in pattern.evidence[1]


def test_chart_pattern_report_requires_matching_structure_snapshot() -> None:
    canonical = snapshot({timeframe: [100.0] * 30 for timeframe in TIMEFRAME_ORDER})
    structure = analyze_market_structure(canonical)
    assert analyze_chart_patterns(canonical, structure).status.value == "COMPLETE"

    other = snapshot({timeframe: [101.0] * 30 for timeframe in TIMEFRAME_ORDER})
    with pytest.raises(ValueError, match="same canonical snapshot"):
        analyze_chart_patterns(other, structure)


def test_bull_flag_scans_recent_swing_combinations_instead_of_only_one_last_pair() -> None:
    item = frame(MarketTimeframe.DAILY, [100.0] * 30, half_range=1.0)
    for index, close in ((0, "100"), (16, "129"), (18, "120"), (24, "125"), (26, "116"), (29, "120")):
        item = _with_price(item, index, close)
    structure = _structure_with_external_swings(
        item,
        [
            _swing(item, index=16, kind=SwingKind.HIGH, price="130"),
            _swing(item, index=18, kind=SwingKind.LOW, price="119"),
            _swing(item, index=24, kind=SwingKind.HIGH, price="126"),
            _swing(item, index=26, kind=SwingKind.LOW, price="115"),
        ],
    )

    result = analyze_timeframe_chart_patterns(item, structure)

    assert any(pattern.kind == ChartPatternKind.BULL_FLAG for pattern in result.patterns)


def test_cup_with_handle_requires_prior_impulse_rims_and_shallow_handle() -> None:
    item = frame(MarketTimeframe.DAILY, [100.0] * 30, half_range=1.0)
    for index, close in ((0, "100"), (10, "119"), (14, "100"), (18, "118.8"), (21, "112"), (29, "116")):
        item = _with_price(item, index, close)
    structure = _structure_with_external_swings(
        item,
        [
            _swing(item, index=10, kind=SwingKind.HIGH, price="120"),
            _swing(item, index=14, kind=SwingKind.LOW, price="99"),
            _swing(item, index=18, kind=SwingKind.HIGH, price="119.8"),
            _swing(item, index=21, kind=SwingKind.LOW, price="112"),
        ],
    )

    result = analyze_timeframe_chart_patterns(item, structure)

    assert any(pattern.kind == ChartPatternKind.CUP_WITH_HANDLE for pattern in result.patterns)


def test_live_preview_never_confirms_before_the_developing_candle_closes() -> None:
    item = _with_developing_close(_frame_with_latest_close("108"), "112")
    structure = _structure_with_external_swings(
        item,
        [
            _swing(item, index=8, kind=SwingKind.LOW, price="100"),
            _swing(item, index=12, kind=SwingKind.HIGH, price="110"),
            _swing(item, index=16, kind=SwingKind.LOW, price="100.4"),
        ],
    )

    result = analyze_timeframe_chart_patterns(item, structure)

    assert result.primary_pattern is not None
    assert result.primary_pattern.state == ChartPatternState.FORMING
    assert result.developing_preview is not None
    assert result.developing_preview.state.value == "BREAKOUT_CLOSE_PENDING"
    assert result.developing_preview.trade_authorization is False


def test_chart_pattern_endpoint_is_deterministic_and_never_returns_a_trade_call() -> None:
    canonical = snapshot({timeframe: [100.0] * 30 for timeframe in TIMEFRAME_ORDER})
    expected = analyze_chart_patterns(canonical, analyze_market_structure(canonical))

    response = TestClient(app).post(
        "/api/v1/research-v2/chart-patterns",
        json=canonical.model_dump(mode="json"),
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["report_id"] == expected.report_id
    assert payload["engine_version"] == "jovado-chart-patterns-1.1.0"
    assert payload["trade_authorization"] is False
