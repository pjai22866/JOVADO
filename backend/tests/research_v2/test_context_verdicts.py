from decimal import Decimal

from app.domains.research_v2.context_verdicts import (
    ContextDirection,
    TrendAlignment,
    build_supplemental_context_verdicts,
)
from app.domains.research_v2.contracts import DataStatus, MarketTimeframe, TIMEFRAME_ORDER
from app.domains.research_v2.delivery_volume import (
    DeliveryObservation,
    DeliverySeries,
    analyze_delivery_volume,
)
from app.domains.research_v2.fno_context import analyze_fno_context
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.domains.research_v2.trend import analyze_trend
from tests.research_v2.helpers import AS_OF, snapshot
from tests.research_v2.test_fno_context import _raw as fno_raw
from tests.research_v2.test_fno_context import _snapshot as fno_snapshot


def _delivery_snapshot():
    canonical = snapshot({timeframe: [100.0] * 25 for timeframe in TIMEFRAME_ORDER})
    frames = []
    for frame in canonical.timeframes:
        if frame.timeframe != MarketTimeframe.DAILY:
            frames.append(frame)
            continue
        candles = list(frame.confirmed_candles)
        candles = [
            candle.model_copy(update={"volume": 200_000 if index == 24 else 100_000})
            for index, candle in enumerate(candles)
        ]
        candles[-1] = candles[-1].model_copy(
            update={"open": Decimal("100"), "high": Decimal("105"), "low": Decimal("99"), "close": Decimal("104")}
        )
        frames.append(frame.model_copy(update={"confirmed_candles": tuple(candles)}))
    return build_canonical_snapshot(
        instrument=canonical.instrument,
        as_of=canonical.as_of,
        exchange_session_date=canonical.exchange_session_date,
        timeframes=frames,
    )


def _delivery_series(canonical, status: DataStatus = DataStatus.READY) -> DeliverySeries:
    daily = canonical.timeframes[TIMEFRAME_ORDER.index(MarketTimeframe.DAILY)]
    percentages = [40.0] * 24 + [60.0]
    return DeliverySeries(
        instrument_id=canonical.instrument.instrument_id,
        status=status,
        retrieved_at=AS_OF,
        observations=tuple(
            DeliveryObservation(
                daily_candle_id=candle.candle_id,
                trading_date=candle.trading_date,
                confirmed_at=candle.end_at,
                traded_quantity=candle.volume,
                deliverable_quantity=int(candle.volume * percentage / 100),
                delivery_pct=Decimal(str(percentage)),
            )
            for candle, percentage in zip(daily.confirmed_candles, percentages)
        ),
        reason="source is one session behind" if status == DataStatus.STALE else None,
    )


def test_delivery_verdict_keeps_last_confirmed_read_when_source_is_stale() -> None:
    canonical = _delivery_snapshot()
    trend = analyze_trend(canonical)
    delivery = analyze_delivery_volume(canonical, _delivery_series(canonical, DataStatus.STALE))
    verdicts = build_supplemental_context_verdicts(trend, delivery, None)

    assert delivery.delivery.status == DataStatus.STALE
    assert verdicts.delivery.status == DataStatus.STALE
    assert verdicts.delivery.headline == "Accumulation evidence"
    assert verdicts.delivery.direction == ContextDirection.BULLISH
    assert verdicts.delivery.summary.startswith("Last confirmed context:")
    assert verdicts.delivery.trade_authorization is False


def test_fno_verdict_distinguishes_short_covering_from_fresh_longs() -> None:
    canonical = fno_snapshot()
    trend = analyze_trend(canonical)
    raw = fno_raw(front_price=102, front_oi=800)
    fno = analyze_fno_context(canonical, raw)
    delivery = analyze_delivery_volume(canonical)
    verdicts = build_supplemental_context_verdicts(trend, delivery, fno)

    assert verdicts.fno.headline == "Short covering—not fresh longs"
    assert verdicts.fno.direction == ContextDirection.BULLISH
    assert "exit-driven" in verdicts.fno.summary
    assert verdicts.fno.trend_alignment in {
        TrendAlignment.CONFIRMS,
        TrendAlignment.CONTRADICTS,
        TrendAlignment.UNAVAILABLE,
    }
    assert verdicts.fno.trade_authorization is False
