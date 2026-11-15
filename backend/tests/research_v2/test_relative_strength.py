from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CanonicalInstrument,
    DataStatus,
    MarketTimeframe,
    TIMEFRAME_ORDER,
)
from app.domains.research_v2.relative_strength import (
    BenchmarkKind,
    BenchmarkSnapshot,
    PullbackRelativeState,
    RelativeDirection,
    RelativeBreakDirection,
    RelativeDivergenceKind,
    RelativeMomentum,
    RelativeState,
    RelativeStrengthCoverage,
    analyze_relative_strength,
)
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.main import app
from tests.research_v2.helpers import AS_OF, frame


def _snapshot(
    symbol: str,
    closes: list[float],
    *,
    developing_close: float | None = None,
    adjustment_mode: AdjustmentMode = AdjustmentMode.RAW,
):
    frames = []
    for timeframe in TIMEFRAME_ORDER:
        item = frame(timeframe, closes, developing_close=developing_close)
        frames.append(
            item.model_copy(
                update={
                    "source": item.source.model_copy(
                        update={
                            "provider_instrument_key": f"fixture:{symbol}:{timeframe}",
                            "adjustment_mode": adjustment_mode,
                        }
                    )
                }
            )
        )
    return build_canonical_snapshot(
        instrument=CanonicalInstrument(
            instrument_id=f"NSE_TEST|{symbol}",
            trading_symbol=symbol,
        ),
        as_of=AS_OF,
        exchange_session_date=AS_OF.date(),
        timeframes=frames,
    )


def _market(canonical) -> BenchmarkSnapshot:
    return BenchmarkSnapshot(kind=BenchmarkKind.MARKET, snapshot=canonical)


def test_ratio_normalization_and_relative_return_use_exact_price_ratio() -> None:
    stock = _snapshot("STOCK", [100, 102, 104, 108, 115, 120])
    benchmark = _snapshot("NIFTY50", [100, 101, 102, 104, 107, 110])
    result = analyze_relative_strength(stock, _market(benchmark))
    daily = result.market.timeframes[2]

    assert daily.current_ratio == Decimal("1.0909")
    assert daily.normalized_index == Decimal("109.0909")
    assert [point.date for point in daily.daily_line] == [
        candle.trading_date for candle in stock.timeframes[2].confirmed_candles
    ]
    assert [point.value for point in daily.daily_line] == [
        Decimal("100"), Decimal("100.9901"), Decimal("101.9608"),
        Decimal("103.8462"), Decimal("107.4766"), Decimal("109.0909"),
    ]
    assert daily.performance[0].stock_return_pct == Decimal("20.0000")
    assert daily.performance[0].benchmark_return_pct == Decimal("10.0000")
    assert daily.performance[0].relative_return_pct == Decimal("9.0909")
    assert daily.direction == RelativeDirection.OUTPERFORMING


def test_falling_less_than_benchmark_is_relative_outperformance() -> None:
    stock = _snapshot("STOCK", [100, 98, 96, 94, 92, 90])
    benchmark = _snapshot("NIFTY50", [100, 96, 92, 88, 84, 80])
    daily = analyze_relative_strength(stock, _market(benchmark)).market.timeframes[2]
    assert daily.direction == RelativeDirection.OUTPERFORMING
    assert daily.performance[0].stock_return_pct == Decimal("-10.0000")
    assert daily.performance[0].relative_return_pct == Decimal("12.5000")


def test_rising_slower_than_benchmark_is_relative_underperformance() -> None:
    stock = _snapshot("STOCK", [100, 101, 102, 103, 104, 105])
    benchmark = _snapshot("NIFTY50", [100, 103, 106, 109, 112, 115])
    daily = analyze_relative_strength(stock, _market(benchmark)).market.timeframes[2]
    assert daily.direction == RelativeDirection.UNDERPERFORMING
    assert daily.state == RelativeState.UNDERPERFORMING_MOMENTUM_UNAVAILABLE


def test_market_and_sector_are_reported_separately_without_averaging() -> None:
    stock = _snapshot("STOCK", list(range(100, 131)))
    market = _snapshot("NIFTY50", list(range(100, 116)) + [115] * 15)
    sector = _snapshot("NIFTYSECTOR", list(range(100, 131, 1)))
    result = analyze_relative_strength(
        stock,
        _market(market),
        BenchmarkSnapshot(kind=BenchmarkKind.SECTOR, snapshot=sector),
    )

    assert result.market.timeframes[2].direction == RelativeDirection.OUTPERFORMING
    assert result.sector is not None
    assert result.sector.timeframes[2].direction == RelativeDirection.MATCHING
    assert "sector_benchmark:unavailable" not in result.quality_flags


def test_missing_sector_does_not_remove_market_analysis() -> None:
    stock = _snapshot("STOCK", list(range(100, 131)))
    market = _snapshot("NIFTY50", [100.0] * 31)
    result = analyze_relative_strength(stock, _market(market))

    assert result.market.timeframes[2].status == DataStatus.READY
    assert result.sector is None
    assert "sector_benchmark:unavailable" in result.quality_flags


def test_new_listing_history_is_provisional_and_still_analyzed() -> None:
    stock = _snapshot("IPO", [100, 101, 103, 104, 106, 108])
    market = _snapshot("NIFTY50", [100, 100, 101, 101, 102, 102])
    daily = analyze_relative_strength(stock, _market(market)).market.timeframes[2]

    assert daily.status == DataStatus.READY
    assert daily.coverage_tier == RelativeStrengthCoverage.PROVISIONAL
    assert daily.performance[0].status == DataStatus.READY
    assert daily.performance[1].status == DataStatus.INSUFFICIENT_DATA
    assert daily.momentum == RelativeMomentum.UNAVAILABLE
    assert daily.state == RelativeState.OUTPERFORMING_MOMENTUM_UNAVAILABLE
    assert "provisional_relative_strength_history" in daily.quality_flags


@pytest.mark.parametrize("missing_index", [5, -1])
def test_missing_benchmark_timestamp_is_not_forward_filled(missing_index: int) -> None:
    stock = _snapshot("STOCK", list(range(100, 112)))
    benchmark = _snapshot("NIFTY50", [100.0] * 12)
    frames = list(benchmark.timeframes)
    daily = frames[2]
    removed = daily.confirmed_candles[missing_index]
    remaining = tuple(item for item in daily.confirmed_candles if item.candle_id != removed.candle_id)
    frames[2] = daily.model_copy(
        update={
            "confirmed_candles": remaining,
            "confirmed_through": remaining[-1].end_at,
        }
    )
    benchmark = build_canonical_snapshot(
        instrument=benchmark.instrument,
        as_of=benchmark.as_of,
        exchange_session_date=benchmark.exchange_session_date,
        timeframes=frames,
    )
    result = analyze_relative_strength(stock, _market(benchmark)).market.timeframes[2]

    assert result.aligned_candles == 11
    assert "unaligned_stock_candles:1" in result.quality_flags
    if missing_index == -1:
        assert not result.daily_line
        assert "latest_daily_closes_unaligned" in result.quality_flags
    else:
        assert len(result.daily_line) == 11
        assert removed.trading_date not in {point.date for point in result.daily_line}


def test_adjustment_mode_mismatch_is_invalid_not_silently_compared() -> None:
    stock = _snapshot("STOCK", list(range(100, 112)), adjustment_mode=AdjustmentMode.RAW)
    benchmark = _snapshot("NIFTY50", [100.0] * 12, adjustment_mode=AdjustmentMode.SPLIT_ADJUSTED)
    daily = analyze_relative_strength(stock, _market(benchmark)).market.timeframes[2]

    assert daily.status == DataStatus.INVALID
    assert daily.current_ratio is None
    assert "adjustment modes" in daily.reason


def test_developing_relative_strength_is_preview_only() -> None:
    stock = _snapshot("STOCK", list(range(100, 112)), developing_close=150)
    benchmark = _snapshot("NIFTY50", [100.0] * 12, developing_close=90)
    with_preview = analyze_relative_strength(stock, _market(benchmark)).market.timeframes[2]
    without_preview = analyze_relative_strength(
        _snapshot("STOCK", list(range(100, 112))),
        _market(_snapshot("NIFTY50", [100.0] * 12)),
    ).market.timeframes[2]

    assert with_preview.daily_line == without_preview.daily_line
    assert with_preview.current_ratio == without_preview.current_ratio
    assert with_preview.direction == without_preview.direction
    assert with_preview.developing_pulse is not None
    assert with_preview.developing_pulse.decision_eligible is False


def test_pullback_that_falls_less_than_benchmark_holds_relative_strength() -> None:
    stock = _snapshot("STOCK", [120, 118, 116, 114, 112, 110])
    benchmark = _snapshot("NIFTY50", [120, 115, 110, 105, 100, 95])
    daily = analyze_relative_strength(stock, _market(benchmark)).market.timeframes[2]
    assert daily.pullback_state == PullbackRelativeState.HOLDING_RELATIVE_STRENGTH


def test_momentum_compares_recent_and_prior_equal_windows() -> None:
    stock = _snapshot("STOCK", [100] * 6 + [100, 101, 103, 106, 110])
    benchmark = _snapshot("NIFTY50", [100.0] * 11)
    daily = analyze_relative_strength(stock, _market(benchmark)).market.timeframes[2]
    assert daily.momentum == RelativeMomentum.IMPROVING


def test_confirmed_ratio_breakout_references_its_pivot_and_not_a_trade_call() -> None:
    stock = _snapshot("STOCK", [100, 102, 110, 105, 103, 111, 115])
    benchmark = _snapshot("NIFTY50", [100.0] * 7)
    daily = analyze_relative_strength(stock, _market(benchmark)).market.timeframes[2]

    assert daily.latest_break is not None
    assert daily.latest_break.direction == RelativeBreakDirection.UP
    assert daily.latest_high is not None
    assert daily.latest_break.pivot_id == daily.latest_high.pivot_id
    assert daily.latest_break.decision_eligible is False


def test_relative_divergence_reuses_confirmed_price_structure_swing_ids() -> None:
    closes = [
        120, 118, 116, 114, 112, 110, 108, 106, 104, 102, 100, 98, 96, 94,
        90, 94, 98, 102, 104, 103, 102, 101, 100, 99, 98, 97, 96, 95, 94, 92,
        89, 93, 95, 96, 97,
    ]
    benchmark_closes = [100.0] * 15 + [99, 98, 97, 96, 95, 94, 93, 92, 91, 90, 89, 88, 87, 86, 85, 84, 90, 91, 92, 93]
    stock = _snapshot("STOCK", closes)
    benchmark = _snapshot("NIFTY50", benchmark_closes)
    daily = analyze_relative_strength(stock, _market(benchmark)).market.timeframes[2]

    bullish = next(item for item in daily.divergences if item.kind == RelativeDivergenceKind.BULLISH)
    assert bullish.current_price < bullish.previous_price
    assert bullish.current_ratio > bullish.previous_ratio
    assert bullish.previous_swing_id != bullish.current_swing_id
    assert bullish.decision_eligible is False


def test_api_is_deterministic_and_exposes_no_score_confidence_or_trade_call() -> None:
    stock = _snapshot("STOCK", list(range(100, 131)))
    market = _market(_snapshot("NIFTY50", [100.0] * 31))
    first = analyze_relative_strength(stock, market)
    assert first == analyze_relative_strength(stock, market)

    response = TestClient(app).post(
        "/api/v1/research-v2/relative-strength",
        json={
            "snapshot": stock.model_dump(mode="json"),
            "market_benchmark": market.model_dump(mode="json"),
            "sector_benchmark": None,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-relative-strength-1.0.1"
    serialized = str(payload).lower()
    assert "score" not in serialized and "confidence" not in serialized
    assert payload["trade_authorization"] is False


def test_clean_room_relative_strength_module_has_no_legacy_import() -> None:
    source = (
        Path(__file__).parents[2]
        / "app/domains/research_v2/relative_strength.py"
    ).read_text(encoding="utf-8")
    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source


def test_daily_cas_finality_clock_does_not_destroy_same_day_benchmark_alignment():
    from datetime import timedelta
    from app.domains.research_v2.relative_strength import analyze_timeframe_relative_strength
    for timeframe, expected in ((MarketTimeframe.DAILY, DataStatus.READY), (MarketTimeframe.FIFTEEN_MINUTES, DataStatus.INSUFFICIENT_DATA)):
        stock = frame(timeframe, [100 + i for i in range(30)])
        benchmark = frame(timeframe, [100 + i * .5 for i in range(30)])
        shifted = tuple(c.model_copy(update={'end_at': c.end_at + timedelta(minutes=5)}) for c in stock.confirmed_candles)
        stock = stock.model_copy(update={'confirmed_candles': shifted, 'confirmed_through': shifted[-1].end_at})
        result = analyze_timeframe_relative_strength(stock, benchmark)
        assert result.status == expected
        assert result.aligned_candles == (30 if timeframe == MarketTimeframe.DAILY else 0)
