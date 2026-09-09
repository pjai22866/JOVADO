from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CandleState,
    CanonicalCandle,
    CanonicalInstrument,
    DataStatus,
    MarketDataSource,
    MarketTimeframe,
    ProviderKind,
    SnapshotStatus,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.domains.research_v2.trend import (
    BiasScope,
    DevelopingPressure,
    HistoryTier,
    TrendBias,
    TrendContext,
    TrendHealthState,
    TrendPhase,
    TrendState,
    TrendStrength,
    analyze_timeframe_trend,
    analyze_trend,
)
from app.main import app

IST = ZoneInfo("Asia/Kolkata")
AS_OF = datetime(2026, 9, 8, 12, 0, tzinfo=IST)
INSTRUMENT = CanonicalInstrument(
    instrument_id="NSE_EQ|INE848E01016",
    trading_symbol="RADHIKAJWE",
)
STEPS = {
    MarketTimeframe.MONTHLY: timedelta(days=30),
    MarketTimeframe.WEEKLY: timedelta(days=7),
    MarketTimeframe.DAILY: timedelta(days=1),
    MarketTimeframe.HOURLY: timedelta(hours=1),
    MarketTimeframe.FIFTEEN_MINUTES: timedelta(minutes=15),
}


def _source(timeframe: MarketTimeframe) -> MarketDataSource:
    return MarketDataSource(
        provider=ProviderKind.UPSTOX,
        provider_instrument_key=f"fixture:{timeframe}",
        retrieved_at=AS_OF,
        adjustment_mode=AdjustmentMode.RAW,
    )


def _candles(timeframe: MarketTimeframe, closes: list[float]) -> tuple[CanonicalCandle, ...]:
    step = STEPS[timeframe]
    result: list[CanonicalCandle] = []
    for index, close in enumerate(closes):
        end_at = AS_OF - (step * (len(closes) - index))
        start_at = end_at - step
        result.append(
            CanonicalCandle(
                candle_id=f"fixture:{timeframe}:{index}",
                timeframe=timeframe,
                state=CandleState.CONFIRMED,
                start_at=start_at,
                end_at=end_at,
                observed_at=AS_OF,
                trading_date=start_at.date(),
                open=Decimal(str(close - 0.2)),
                high=Decimal(str(close + 1.0)),
                low=Decimal(str(close - 1.0)),
                close=Decimal(str(close)),
                volume=100_000 + index,
                completion_ratio=Decimal("1"),
            )
        )
    return tuple(result)


def _frame(
    timeframe: MarketTimeframe,
    closes: list[float],
    *,
    developing_close: float | None = None,
) -> TimeframeSnapshot:
    candles = _candles(timeframe, closes)
    developing = None
    if developing_close is not None:
        step = STEPS[timeframe]
        start_at = candles[-1].end_at
        developing = CanonicalCandle(
            candle_id=f"fixture:{timeframe}:developing",
            timeframe=timeframe,
            state=CandleState.DEVELOPING,
            start_at=start_at,
            end_at=start_at + step,
            observed_at=AS_OF,
            trading_date=start_at.date(),
            open=candles[-1].close,
            high=Decimal(str(max(float(candles[-1].close), developing_close) + 1.0)),
            low=Decimal(str(min(float(candles[-1].close), developing_close) - 1.0)),
            close=Decimal(str(developing_close)),
            volume=45_000,
            completion_ratio=Decimal("0.5"),
        )
    return TimeframeSnapshot(
        timeframe=timeframe,
        status=DataStatus.READY,
        source=_source(timeframe),
        confirmed_candles=candles,
        confirmed_through=candles[-1].end_at,
        developing_candle=developing,
        completion_ratio=developing.completion_ratio if developing else None,
    )


def _snapshot(closes_by_timeframe: dict[MarketTimeframe, list[float]]):
    return build_canonical_snapshot(
        instrument=INSTRUMENT,
        as_of=AS_OF,
        exchange_session_date=AS_OF.date(),
        timeframes=tuple(
            _frame(timeframe, closes_by_timeframe[timeframe])
            for timeframe in TIMEFRAME_ORDER
        ),
    )


def test_clean_rise_is_established_bullish_with_wilder_direction() -> None:
    frame = _frame(MarketTimeframe.DAILY, [100.0 + (index * 0.8) for index in range(220)])

    result = analyze_timeframe_trend(frame)

    assert result.state == TrendState.BULLISH
    assert result.phase == TrendPhase.IMPULSE
    assert result.strength == TrendStrength.ESTABLISHED
    assert result.history_tier == HistoryTier.LONG_HISTORY
    assert result.scored_evidence_weight == 100
    assert result.direction_score >= 90
    assert result.metrics is not None
    assert result.metrics.plus_di14 > result.metrics.minus_di14
    assert result.metrics.adx14 == Decimal("100.0000")
    assert result.metrics.ema200 is not None
    assert result.health is not None
    assert result.health.state == TrendHealthState.EXTENDED
    assert not result.health.trade_authorization


def test_gentle_established_rise_is_healthy_not_extended() -> None:
    result = analyze_timeframe_trend(
        _frame(MarketTimeframe.DAILY, [100.0 + (index * 0.2) for index in range(120)])
    )

    assert result.state == TrendState.BULLISH
    assert result.health is not None
    assert result.health.state == TrendHealthState.HEALTHY
    assert result.health.score >= 60
    assert result.health.metrics.extension_from_ema20_atr < Decimal("2.5")


def test_intact_ema_zone_pullback_is_not_mislabelled_as_broken_trend() -> None:
    closes = [100.0 + (index * 0.3) for index in range(60)] + [114.7]

    result = analyze_timeframe_trend(_frame(MarketTimeframe.DAILY, closes))

    assert result.state == TrendState.BULLISH
    assert result.phase == TrendPhase.PULLBACK
    assert result.health is not None
    assert result.health.state == TrendHealthState.HEALTHY_PULLBACK
    assert result.health.deterioration_signals
    assert result.metrics is not None
    assert result.metrics.ema50 < result.metrics.close < result.metrics.ema20


def test_established_direction_with_multiple_contracting_trajectories_is_weakening() -> None:
    closes = [100.0 + (index * 0.4) for index in range(100)] + [
        140.0 + ((index % 2) * 0.1) for index in range(10)
    ]

    result = analyze_timeframe_trend(_frame(MarketTimeframe.DAILY, closes))

    assert result.state == TrendState.BULLISH
    assert result.health is not None
    assert result.health.state == TrendHealthState.WEAKENING
    assert len(result.health.deterioration_signals) >= 2


def test_extended_trend_with_multiple_deteriorations_is_exhausted_not_a_top_call() -> None:
    closes = [100.0 + index for index in range(60)] + [158.4]

    result = analyze_timeframe_trend(_frame(MarketTimeframe.DAILY, closes))

    assert result.state == TrendState.BULLISH
    assert result.health is not None
    assert result.health.state == TrendHealthState.EXHAUSTED
    assert result.health.metrics.extension_from_ema20_atr >= Decimal("2.5")
    assert len(result.health.deterioration_signals) >= 2
    assert not result.health.trade_authorization


def test_clean_decline_is_established_bearish() -> None:
    frame = _frame(MarketTimeframe.WEEKLY, [300.0 - (index * 0.8) for index in range(220)])

    result = analyze_timeframe_trend(frame)

    assert result.state == TrendState.BEARISH
    assert result.phase == TrendPhase.IMPULSE
    assert result.strength == TrendStrength.ESTABLISHED
    assert result.direction_score <= -90
    assert result.metrics is not None
    assert result.metrics.minus_di14 > result.metrics.plus_di14
    assert result.health is not None
    assert result.health.state == TrendHealthState.EXTENDED
    assert result.health.metrics.aligned_di_spread > 0
    assert result.health.metrics.aligned_momentum_atr > 0


def test_choppy_range_is_not_forced_into_directional_trend() -> None:
    closes = [99.0 if index % 2 == 0 else 101.0 for index in range(120)]

    result = analyze_timeframe_trend(_frame(MarketTimeframe.HOURLY, closes))

    assert result.state == TrendState.SIDEWAYS
    assert result.phase == TrendPhase.CONSOLIDATION
    assert result.strength == TrendStrength.NO_TREND
    assert result.health is not None
    assert result.health.state == TrendHealthState.NO_TREND
    assert result.health.score == 0


def test_perfectly_flat_history_handles_zero_atr_as_sideways() -> None:
    candles = tuple(
        candle.model_copy(
            update={
                "open": Decimal("100"),
                "high": Decimal("100"),
                "low": Decimal("100"),
                "close": Decimal("100"),
            }
        )
        for candle in _candles(MarketTimeframe.DAILY, [100.0] * 80)
    )
    frame = TimeframeSnapshot(
        timeframe=MarketTimeframe.DAILY,
        status=DataStatus.READY,
        source=_source(MarketTimeframe.DAILY),
        confirmed_candles=candles,
        confirmed_through=candles[-1].end_at,
    )

    result = analyze_timeframe_trend(frame)

    assert result.state == TrendState.SIDEWAYS
    assert result.metrics is not None
    assert result.metrics.atr14 == Decimal("0.0000")
    assert result.metrics.adx14 == Decimal("0.0000")


def test_early_history_uses_available_evidence_without_claiming_established_trend() -> None:
    result = analyze_timeframe_trend(
        _frame(MarketTimeframe.FIFTEEN_MINUTES, [100.0 + index for index in range(35)])
    )

    assert result.status == DataStatus.READY
    assert result.state == TrendState.PROVISIONAL_BULLISH
    assert result.history_tier == HistoryTier.EARLY
    assert result.scored_evidence_weight == 65
    assert result.confidence_score <= 60
    assert result.metrics is not None
    assert result.metrics.ema50 is None
    assert result.metrics.ema50_slope_atr is None
    assert result.metrics.above_ema20_ratio is None
    assert "ema50_unavailable_not_scored" in result.quality_flags
    assert result.health is not None
    assert result.health.state == TrendHealthState.DEVELOPING


def test_too_short_history_is_explicitly_insufficient_not_neutral() -> None:
    result = analyze_timeframe_trend(
        _frame(MarketTimeframe.FIFTEEN_MINUTES, [100.0 + index for index in range(27)])
    )

    assert result.status == DataStatus.INSUFFICIENT_DATA
    assert result.state == TrendState.INSUFFICIENT_DATA
    assert result.history_tier == HistoryTier.INSUFFICIENT
    assert result.reason == "requires at least 28 confirmed candles; received 27"
    assert result.metrics is None
    assert result.health is None


def test_source_stale_state_is_preserved_instead_of_becoming_neutral() -> None:
    candles = _candles(MarketTimeframe.DAILY, [100.0 + index for index in range(80)])
    stale = TimeframeSnapshot(
        timeframe=MarketTimeframe.DAILY,
        status=DataStatus.STALE,
        source=_source(MarketTimeframe.DAILY),
        confirmed_candles=candles,
        confirmed_through=candles[-1].end_at,
        reason="provider data is stale",
    )

    result = analyze_timeframe_trend(stale)

    assert result.status == DataStatus.STALE
    assert result.state == TrendState.INSUFFICIENT_DATA
    assert result.reason == "provider data is stale"


def test_developing_candle_reports_pressure_without_rewriting_confirmed_state() -> None:
    closes = [100.0 + (index * 0.5) for index in range(100)]
    confirmed_result = analyze_timeframe_trend(_frame(MarketTimeframe.DAILY, closes))
    live_result = analyze_timeframe_trend(
        _frame(MarketTimeframe.DAILY, closes, developing_close=120.0)
    )

    assert confirmed_result.state == TrendState.BULLISH
    assert live_result.state == confirmed_result.state
    assert live_result.direction_score == confirmed_result.direction_score
    assert live_result.health == confirmed_result.health
    assert live_result.developing_pulse is not None
    assert live_result.developing_pulse.pressure == DevelopingPressure.DOWN
    assert not live_result.developing_pulse.decision_eligible


def test_monthly_weekly_alignment_owns_multi_timeframe_bias() -> None:
    rising = [100.0 + (index * 0.5) for index in range(100)]
    falling = [200.0 - (index * 0.5) for index in range(100)]
    snapshot = _snapshot(
        {
            MarketTimeframe.MONTHLY: rising,
            MarketTimeframe.WEEKLY: rising,
            MarketTimeframe.DAILY: falling,
            MarketTimeframe.HOURLY: falling,
            MarketTimeframe.FIFTEEN_MINUTES: falling,
        }
    )

    report = analyze_trend(snapshot)

    assert report.status == SnapshotStatus.COMPLETE
    assert report.multi_timeframe.bias == TrendBias.BULLISH
    assert report.multi_timeframe.bias_scope == BiasScope.FULL_HTF
    assert report.multi_timeframe.context == TrendContext.HTF_BULLISH_LOWER_PULLBACK
    assert report.multi_timeframe.higher_timeframe_alignment == "ALIGNED_BULLISH"
    assert not report.multi_timeframe.trade_authorization


def test_report_id_and_output_are_deterministic() -> None:
    rising = [100.0 + (index * 0.4) for index in range(80)]
    snapshot = _snapshot({timeframe: rising for timeframe in TIMEFRAME_ORDER})

    first = analyze_trend(snapshot)
    second = analyze_trend(snapshot)

    assert first == second
    assert first.report_id == second.report_id
    assert first.multi_timeframe.context == TrendContext.HTF_BULLISH_ALIGNED


def test_weekly_and_daily_can_create_explicit_weekly_led_bias_without_monthly() -> None:
    rising = [100.0 + (index * 0.4) for index in range(80)]
    short = [100.0 + (index * 0.4) for index in range(27)]
    snapshot = _snapshot(
        {
            MarketTimeframe.MONTHLY: short,
            MarketTimeframe.WEEKLY: rising,
            MarketTimeframe.DAILY: rising,
            MarketTimeframe.HOURLY: rising,
            MarketTimeframe.FIFTEEN_MINUTES: rising,
        }
    )

    report = analyze_trend(snapshot)

    assert report.status == SnapshotStatus.PARTIAL
    assert report.multi_timeframe.bias == TrendBias.BULLISH
    assert report.multi_timeframe.bias_scope == BiasScope.WEEKLY_LED
    assert report.multi_timeframe.anchor_timeframe == MarketTimeframe.WEEKLY
    assert report.multi_timeframe.confirmation_timeframe == MarketTimeframe.DAILY
    assert (
        report.multi_timeframe.higher_timeframe_alignment
        == "WEEKLY_LED_ALIGNED_BULLISH"
    )


def test_trend_api_accepts_only_a_valid_canonical_snapshot() -> None:
    rising = [100.0 + (index * 0.4) for index in range(80)]
    snapshot = _snapshot({timeframe: rising for timeframe in TIMEFRAME_ORDER})

    response = TestClient(app).post(
        "/api/v1/research-v2/trend",
        json=snapshot.model_dump(mode="json"),
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-trend-1.2.0"
    assert payload["timeframes"][0]["health"]["state"] in {
        "HEALTHY",
        "EXTENDED",
    }
    assert payload["multi_timeframe"]["bias"] == "BULLISH"
    assert [item["timeframe"] for item in payload["timeframes"]] == [
        "M",
        "W",
        "D",
        "1H",
        "15m",
    ]


def test_clean_room_module_does_not_import_inherited_analysis_engines() -> None:
    source = (Path(__file__).parents[2] / "app/domains/research_v2/trend.py").read_text(
        encoding="utf-8"
    )

    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
