from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import DataStatus, MarketTimeframe, TIMEFRAME_ORDER
from app.domains.research_v2.fair_value_gaps import (
    FvgDirection,
    FvgLifecycle,
    FvgQualification,
    LiveFvgState,
    analyze_fair_value_gaps,
    analyze_timeframe_fair_value_gaps,
)
from app.main import app
from tests.research_v2.helpers import frame, snapshot


BASE = [100.0] * 22


def _fvg_frame(*, bearish: bool = False, live: float | None = None):
    item = frame(MarketTimeframe.HOURLY, BASE, half_range=0.5, developing_close=live)
    candles = list(item.confirmed_candles)
    if bearish:
        candles[14] = candles[14].model_copy(update={"open": Decimal("100"), "high": Decimal("100.5"), "low": Decimal("99.5"), "close": Decimal("100")})
        candles[15] = candles[15].model_copy(update={"open": Decimal("100"), "high": Decimal("100.2"), "low": Decimal("95.8"), "close": Decimal("96")})
        candles[16] = candles[16].model_copy(update={"open": Decimal("96"), "high": Decimal("98"), "low": Decimal("95"), "close": Decimal("96")})
        for index in range(17, len(candles)):
            candles[index] = candles[index].model_copy(update={"open": Decimal("96"), "high": Decimal("96.5"), "low": Decimal("95.5"), "close": Decimal("96")})
    else:
        candles[14] = candles[14].model_copy(update={"open": Decimal("100"), "high": Decimal("100.5"), "low": Decimal("99.5"), "close": Decimal("100")})
        candles[15] = candles[15].model_copy(update={"open": Decimal("100"), "high": Decimal("104.2"), "low": Decimal("99.8"), "close": Decimal("104")})
        candles[16] = candles[16].model_copy(update={"open": Decimal("104"), "high": Decimal("105"), "low": Decimal("102"), "close": Decimal("104")})
        for index in range(17, len(candles)):
            candles[index] = candles[index].model_copy(update={"open": Decimal("104"), "high": Decimal("104.5"), "low": Decimal("103.5"), "close": Decimal("104")})
    developing = item.developing_candle
    if developing is not None:
        developing = developing.model_copy(
            update=(
                {"open": Decimal("96"), "high": Decimal("99"), "low": Decimal("95.5"), "close": Decimal(str(live))}
                if bearish
                else {"open": Decimal("104"), "high": Decimal("104.5"), "low": Decimal("101"), "close": Decimal(str(live))}
            )
        )
    return item.model_copy(update={"confirmed_candles": tuple(candles), "developing_candle": developing})


def test_bullish_three_candle_fvg_has_exact_boundaries_and_displacement() -> None:
    result = analyze_timeframe_fair_value_gaps(_fvg_frame())
    gap = next(gap for gap in result.gaps if gap.third_index == 16)

    assert gap.direction == FvgDirection.BULLISH
    assert gap.lower == Decimal("100.5000")
    assert gap.upper == Decimal("102.0000")
    assert gap.midpoint == Decimal("101.2500")
    assert gap.qualification == FvgQualification.DISPLACEMENT_QUALIFIED


def test_bearish_fvg_is_exact_mirror() -> None:
    result = analyze_timeframe_fair_value_gaps(_fvg_frame(bearish=True))
    gap = next(gap for gap in result.gaps if gap.third_index == 16)

    assert gap.direction == FvgDirection.BEARISH
    assert gap.lower == Decimal("98.0000")
    assert gap.upper == Decimal("99.5000")


def test_partial_midpoint_fill_and_full_fill_are_separate() -> None:
    item = _fvg_frame()
    candles = list(item.confirmed_candles)
    candles[17] = candles[17].model_copy(update={"low": Decimal("101.6")})
    partial = analyze_timeframe_fair_value_gaps(item.model_copy(update={"confirmed_candles": tuple(candles)}))
    partial_gap = next(gap for gap in partial.gaps if gap.third_index == 16)
    assert partial_gap.lifecycle == FvgLifecycle.PARTIAL
    assert Decimal("0") < partial_gap.fill_ratio < Decimal("0.5")

    candles[18] = candles[18].model_copy(update={"low": Decimal("100.4")})
    filled = analyze_timeframe_fair_value_gaps(item.model_copy(update={"confirmed_candles": tuple(candles)}))
    filled_gap = next(gap for gap in filled.gaps if gap.third_index == 16)
    assert filled_gap.lifecycle == FvgLifecycle.FILLED
    assert filled_gap.fill_ratio == Decimal("1.0000")


def test_live_fvg_interaction_is_preview_only() -> None:
    item = _fvg_frame(live=103)
    gap = next(gap for gap in analyze_timeframe_fair_value_gaps(item).gaps if gap.third_index == 16)

    assert gap.live_probe is not None
    assert gap.live_probe.state in {LiveFvgState.MIDPOINT_PENDING, LiveFvgState.FILL_PENDING}
    assert not gap.live_probe.decision_eligible


def test_short_new_listing_history_is_explicitly_insufficient() -> None:
    result = analyze_timeframe_fair_value_gaps(
        frame(MarketTimeframe.DAILY, [100, 101, 103, 104, 105], half_range=0.5)
    )
    assert result.status == DataStatus.INSUFFICIENT_DATA
    assert not result.gaps
    assert "14 confirmed candles" in result.reason


def test_all_timeframes_are_independent() -> None:
    canonical = snapshot({timeframe: BASE for timeframe in TIMEFRAME_ORDER})
    changed = tuple(_fvg_frame().model_copy(update={"timeframe": timeframe}) if timeframe == MarketTimeframe.HOURLY else item for timeframe, item in zip(TIMEFRAME_ORDER, canonical.timeframes))
    canonical = canonical.model_copy(update={"timeframes": changed})
    # Rebuild fingerprint after replacing the hourly observations.
    from app.domains.research_v2.snapshot import build_canonical_snapshot
    canonical = build_canonical_snapshot(instrument=canonical.instrument, as_of=canonical.as_of, exchange_session_date=canonical.exchange_session_date, timeframes=changed)
    report = analyze_fair_value_gaps(canonical)

    assert tuple(item.timeframe for item in report.timeframes) == TIMEFRAME_ORDER
    assert report.timeframes[3].gaps
    assert all(gap.timeframe == MarketTimeframe.HOURLY for gap in report.timeframes[3].gaps)


def test_api_is_deterministic_and_never_issues_trade_signal() -> None:
    canonical = snapshot({timeframe: BASE for timeframe in TIMEFRAME_ORDER})
    first = analyze_fair_value_gaps(canonical)
    assert first == analyze_fair_value_gaps(canonical)
    response = TestClient(app).post("/api/v1/research-v2/fair-value-gaps", json=canonical.model_dump(mode="json"))
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-fvg-1.0.1"
    assert payload["trade_authorization"] is False
    assert "score" not in str(payload).lower()


def test_clean_room_fvg_module_has_no_legacy_import() -> None:
    source = (Path(__file__).parents[2] / "app/domains/research_v2/fair_value_gaps.py").read_text(encoding="utf-8")
    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source


def test_inversion_retest_beyond_buffer_preserves_first_break():
    from app.domains.research_v2.fair_value_gaps import _history_state, DEFAULT_FAIR_VALUE_GAP_CONFIG
    for direction, closes, highs, lows in (
        (FvgDirection.BULLISH, [99, 98], [99.5, 100.5], [98.5, 97.5]),
        (FvgDirection.BEARISH, [103, 104], [103.5, 104.5], [102.5, 101.5]),
    ):
        item = frame(MarketTimeframe.HOURLY, closes, half_range=0.5)
        bars = tuple(c.model_copy(update={"high":Decimal(str(h)), "low":Decimal(str(l))}) for c,h,l in zip(item.confirmed_candles,highs,lows))
        result = _history_state(direction, 100, 102, bars, 0, [1.0, 1.0], DEFAULT_FAIR_VALUE_GAP_CONFIG)
        assert result[0] == FvgLifecycle.INVERTED
        assert result[-2:] == (0, 1)
