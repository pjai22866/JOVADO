from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CandleState,
    CanonicalCandle,
    CanonicalInstrument,
    MarketDataSource,
    MarketTimeframe,
    ProviderKind,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.snapshot import build_canonical_snapshot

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


def source(timeframe: MarketTimeframe) -> MarketDataSource:
    return MarketDataSource(
        provider=ProviderKind.UPSTOX,
        provider_instrument_key=f"fixture:{timeframe}",
        retrieved_at=AS_OF,
        adjustment_mode=AdjustmentMode.RAW,
    )


def candles(
    timeframe: MarketTimeframe,
    closes: list[float],
    *,
    half_range: float = 1.0,
) -> tuple[CanonicalCandle, ...]:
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
                open=Decimal(str(close)),
                high=Decimal(str(close + half_range)),
                low=Decimal(str(close - half_range)),
                close=Decimal(str(close)),
                volume=100_000 + index,
                completion_ratio=Decimal("1"),
            )
        )
    return tuple(result)


def frame(
    timeframe: MarketTimeframe,
    closes: list[float],
    *,
    developing_close: float | None = None,
    half_range: float = 1.0,
) -> TimeframeSnapshot:
    confirmed = candles(timeframe, closes, half_range=half_range)
    developing = None
    if developing_close is not None:
        step = STEPS[timeframe]
        start_at = confirmed[-1].end_at
        developing = CanonicalCandle(
            candle_id=f"fixture:{timeframe}:developing",
            timeframe=timeframe,
            state=CandleState.DEVELOPING,
            start_at=start_at,
            end_at=start_at + step,
            observed_at=AS_OF,
            trading_date=start_at.date(),
            open=confirmed[-1].close,
            high=Decimal(
                str(max(float(confirmed[-1].close), developing_close) + half_range)
            ),
            low=Decimal(
                str(min(float(confirmed[-1].close), developing_close) - half_range)
            ),
            close=Decimal(str(developing_close)),
            volume=50_000,
            completion_ratio=Decimal("0.5"),
        )
    return TimeframeSnapshot(
        timeframe=timeframe,
        status="READY",
        source=source(timeframe),
        confirmed_candles=confirmed,
        confirmed_through=confirmed[-1].end_at,
        developing_candle=developing,
        completion_ratio=developing.completion_ratio if developing else None,
    )


def snapshot(closes_by_timeframe: dict[MarketTimeframe, list[float]]):
    return build_canonical_snapshot(
        instrument=INSTRUMENT,
        as_of=AS_OF,
        exchange_session_date=AS_OF.date(),
        timeframes=tuple(
            frame(timeframe, closes_by_timeframe[timeframe])
            for timeframe in TIMEFRAME_ORDER
        ),
    )
