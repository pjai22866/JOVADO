from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.domains.research_v2.contracts import (
    CandleState,
    CanonicalInstrument,
    DataStatus,
    MarketTimeframe,
    ProviderKind,
    TIMEFRAME_ORDER,
)
from app.domains.research_v2.market_regime import (
    BreadthAlignment,
    BreadthDirection,
    BreadthObservation,
    BreadthSeries,
    ImpliedVolatilityState,
    MarketAlignment,
    MarketEnvironment,
    MarketRegimeState,
    RealizedVolatilityState,
    analyze_market_regime,
)
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.domains.research_v2.market_structure import StructureState, analyze_market_structure
from app.domains.research_v2.trend import analyze_trend
from app.main import app
from tests.research_v2.helpers import AS_OF, frame


def _snapshot(
    symbol: str,
    closes: list[float],
    *,
    developing_close: float | None = None,
    last_range: float | None = None,
):
    frames = []
    for timeframe in TIMEFRAME_ORDER:
        item = frame(timeframe, closes, developing_close=developing_close)
        if last_range is not None:
            candles = list(item.confirmed_candles)
            last = candles[-1]
            candles[-1] = last.model_copy(
                update={
                    "high": last.close + Decimal(str(last_range)),
                    "low": max(Decimal("0.01"), last.close - Decimal(str(last_range))),
                }
            )
            item = item.model_copy(update={"confirmed_candles": tuple(candles)})
        frames.append(
            item.model_copy(
                update={
                    "source": item.source.model_copy(
                        update={"provider_instrument_key": f"fixture:{symbol}:{timeframe}"}
                    )
                }
            )
        )
    return build_canonical_snapshot(
        instrument=CanonicalInstrument(
            instrument_id=f"NSE_INDEX|{symbol}",
            segment="NSE_INDEX",
            trading_symbol=symbol,
        ),
        as_of=AS_OF,
        exchange_session_date=AS_OF.date(),
        timeframes=frames,
    )


def _breadth(
    market,
    *,
    advances: int,
    declines: int,
    history: int = 5,
    exact_latest: bool = True,
    developing: bool = False,
) -> BreadthSeries:
    daily = market.timeframes[TIMEFRAME_ORDER.index(MarketTimeframe.DAILY)]
    observations = []
    for candle in daily.confirmed_candles[-history:]:
        end_at = candle.end_at
        if candle is daily.confirmed_candles[-1] and not exact_latest:
            end_at = candle.end_at.replace(microsecond=1)
        observations.append(
            BreadthObservation(
                timeframe=MarketTimeframe.DAILY,
                state=CandleState.CONFIRMED,
                end_at=end_at,
                observed_at=AS_OF,
                advances=advances,
                declines=declines,
                unchanged=0,
                universe_count=advances + declines,
                new_52_week_highs=advances // 10,
                new_52_week_lows=declines // 10,
                completion_ratio=Decimal("1"),
            )
        )
    if developing:
        candle = daily.developing_candle
        assert candle is not None
        observations.append(
            BreadthObservation(
                timeframe=MarketTimeframe.DAILY,
                state=CandleState.DEVELOPING,
                end_at=candle.end_at,
                observed_at=AS_OF,
                advances=70,
                declines=30,
                unchanged=0,
                universe_count=100,
                completion_ratio=Decimal("0.5"),
            )
        )
    return BreadthSeries(
        universe_id="NSE_EQ_ALL",
        status=DataStatus.READY,
        provider=ProviderKind.NSE,
        retrieved_at=AS_OF,
        observations=tuple(observations),
    )


def test_strong_confirmed_uptrend_is_trending_up_across_timeframes() -> None:
    market = _snapshot("NIFTY50", [100 + index * 2 for index in range(70)])
    report = analyze_market_regime(market)

    assert all(item.regime == MarketRegimeState.TRENDING_UP for item in report.timeframes)
    assert report.top_down.alignment == MarketAlignment.BULLISH_ALIGNED
    assert report.top_down.environment == MarketEnvironment.SUPPORTIVE


def test_strong_confirmed_downtrend_is_trending_down() -> None:
    market = _snapshot("NIFTY50", [300 - index * 2 for index in range(70)])
    report = analyze_market_regime(market)

    assert all(item.regime == MarketRegimeState.TRENDING_DOWN for item in report.timeframes)
    assert report.top_down.alignment == MarketAlignment.BEARISH_ALIGNED
    assert report.top_down.environment == MarketEnvironment.DEFENSIVE


def test_flat_market_is_range_not_directional_trend() -> None:
    report = analyze_market_regime(_snapshot("NIFTY50", [100.0] * 70))
    daily = report.timeframes[2]

    assert daily.regime == MarketRegimeState.RANGE
    assert report.top_down.alignment == MarketAlignment.RANGE_DOMINANT
    assert report.top_down.environment == MarketEnvironment.NEUTRAL


def test_bearish_breadth_divergence_downgrades_bullish_environment_to_mixed() -> None:
    market = _snapshot("NIFTY50", [100 + index * 2 for index in range(70)])
    report = analyze_market_regime(market, _breadth(market, advances=20, declines=80))
    daily = report.timeframes[2]

    assert daily.breadth.direction == BreadthDirection.BROADLY_NEGATIVE
    assert daily.breadth.alignment == BreadthAlignment.NEGATIVE_DIVERGENCE
    assert report.top_down.environment == MarketEnvironment.MIXED


def test_bullish_breadth_divergence_is_visible_inside_downtrend() -> None:
    market = _snapshot("NIFTY50", [300 - index * 2 for index in range(70)])
    report = analyze_market_regime(market, _breadth(market, advances=80, declines=20))

    assert report.timeframes[2].breadth.alignment == BreadthAlignment.POSITIVE_DIVERGENCE
    assert report.top_down.environment == MarketEnvironment.MIXED


def test_breadth_counts_must_match_the_declared_universe() -> None:
    with pytest.raises(ValidationError, match="universe_count"):
        BreadthObservation(
            timeframe=MarketTimeframe.DAILY,
            state=CandleState.CONFIRMED,
            end_at=AS_OF,
            observed_at=AS_OF,
            advances=60,
            declines=30,
            unchanged=0,
            universe_count=100,
            completion_ratio=Decimal("1"),
        )


def test_breadth_is_not_forward_filled_across_a_missing_market_period() -> None:
    market = _snapshot("NIFTY50", [100 + index for index in range(70)])
    report = analyze_market_regime(
        market,
        _breadth(market, advances=60, declines=40, exact_latest=False),
    )
    daily = report.timeframes[2]

    assert daily.breadth.status == DataStatus.INSUFFICIENT_DATA
    assert daily.breadth.alignment == BreadthAlignment.UNAVAILABLE


def test_realized_volatility_expansion_uses_atr_percent_relative_to_own_baseline() -> None:
    quiet = analyze_market_regime(_snapshot("NIFTY50", [100.0] * 70)).timeframes[2]
    expanded = analyze_market_regime(
        _snapshot("NIFTY50", [100.0] * 70, last_range=25)
    ).timeframes[2]

    assert quiet.realized_volatility.state == RealizedVolatilityState.NORMAL
    assert expanded.realized_volatility.state in {
        RealizedVolatilityState.EXPANDING,
        RealizedVolatilityState.HIGH,
    }
    assert expanded.realized_volatility.ratio_to_baseline > quiet.realized_volatility.ratio_to_baseline


def test_india_vix_is_optional_and_extreme_relative_value_stays_separate() -> None:
    market = _snapshot("NIFTY50", [100 + index for index in range(70)])
    vix = _snapshot("INDIAVIX", [15.0] * 69 + [30.0])
    daily = analyze_market_regime(market, india_vix_snapshot=vix).timeframes[2]

    assert daily.implied_volatility.status == DataStatus.READY
    assert daily.implied_volatility.state == ImpliedVolatilityState.EXTREME
    assert daily.implied_volatility.current == Decimal("30.0")
    assert daily.realized_volatility.state is not None


def test_developing_market_and_breadth_are_preview_only() -> None:
    market = _snapshot(
        "NIFTY50",
        [100 + index for index in range(70)],
        developing_close=250,
    )
    with_preview = analyze_market_regime(
        market,
        _breadth(market, advances=60, declines=40, developing=True),
    ).timeframes[2]
    confirmed_only_market = _snapshot("NIFTY50", [100 + index for index in range(70)])
    without_preview = analyze_market_regime(confirmed_only_market).timeframes[2]

    assert with_preview.regime == without_preview.regime
    assert with_preview.developing_pulse is not None
    assert with_preview.developing_pulse.decision_eligible is False
    assert with_preview.breadth.developing_pulse is not None
    assert with_preview.breadth.developing_pulse.decision_eligible is False


def test_missing_optional_context_is_explicit_without_removing_regime() -> None:
    report = analyze_market_regime(_snapshot("NIFTY50", [100 + index for index in range(70)]))

    assert report.status.value == "COMPLETE"
    assert "breadth:unavailable" in report.quality_flags
    assert "india_vix:unavailable" in report.quality_flags
    assert all(item.status == DataStatus.READY for item in report.timeframes)


def test_injected_report_must_belong_to_same_market_snapshot() -> None:
    first = _snapshot("NIFTY50", [100 + index for index in range(70)])
    second = _snapshot("NIFTYBANK", [200 + index for index in range(70)])
    with pytest.raises(ValueError, match="trend report"):
        analyze_market_regime(first, trend_report=analyze_trend(second))


def test_opposing_external_structure_downgrades_trend_to_transition() -> None:
    market = _snapshot("NIFTY50", [100 + index * 2 for index in range(70)])
    structure = analyze_market_structure(market)
    frames = list(structure.timeframes)
    daily = frames[2]
    assert daily.external is not None
    frames[2] = daily.model_copy(
        update={
            "external": daily.external.model_copy(update={"state": StructureState.BEARISH})
        }
    )
    structure = structure.model_copy(update={"timeframes": tuple(frames)})

    result = analyze_market_regime(market, structure_report=structure).timeframes[2]
    assert result.regime == MarketRegimeState.TRANSITION
    assert result.directional_bias.value == "MIXED"
    assert "disagree" in result.evidence[-1]


def test_api_is_deterministic_and_has_no_score_confidence_or_trade_call() -> None:
    market = _snapshot("NIFTY50", [100 + index for index in range(70)])
    breadth = _breadth(market, advances=60, declines=40)
    first = analyze_market_regime(market, breadth)
    assert first == analyze_market_regime(market, breadth)

    response = TestClient(app).post(
        "/api/v1/research-v2/market-regime",
        json={
            "market_snapshot": market.model_dump(mode="json"),
            "breadth": breadth.model_dump(mode="json"),
            "india_vix_snapshot": None,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-market-regime-1.0.0"
    serialized = str(payload).lower()
    assert "score" not in serialized and "confidence" not in serialized
    assert payload["trade_authorization"] is False


def test_clean_room_market_regime_module_has_no_legacy_import() -> None:
    source = (
        Path(__file__).parents[2] / "app/domains/research_v2/market_regime.py"
    ).read_text(encoding="utf-8")
    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
