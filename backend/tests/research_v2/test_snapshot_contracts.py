from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CandleState,
    CanonicalCandle,
    CanonicalInstrument,
    CanonicalMarketSnapshot,
    DataStatus,
    MarketDataSource,
    MarketTimeframe,
    ProviderInstrumentRef,
    ProviderKind,
    SnapshotStatus,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.snapshot import build_canonical_snapshot


IST = ZoneInfo("Asia/Kolkata")
AS_OF = datetime(2026, 9, 8, 12, 7, tzinfo=IST)
INSTRUMENT = CanonicalInstrument(
    instrument_id="NSE_EQ|INE848E01016",
    exchange="nse",
    segment="nse_eq",
    trading_symbol="radhikajwe",
    isin="INE848E01016",
    provider_refs=(
        ProviderInstrumentRef(
            provider=ProviderKind.UPSTOX,
            instrument_key="NSE_EQ|INE848E01016",
            trading_symbol="RADHIKAJWE",
        ),
    ),
)


def _source() -> MarketDataSource:
    return MarketDataSource(
        provider=ProviderKind.UPSTOX,
        provider_instrument_key="NSE_EQ|INE848E01016",
        retrieved_at=AS_OF,
        adjustment_mode=AdjustmentMode.RAW,
    )


def _confirmed(timeframe: MarketTimeframe, *, end_at: datetime | None = None) -> CanonicalCandle:
    resolved_end = end_at or datetime(2026, 9, 5, 15, 30, tzinfo=IST)
    start_at = resolved_end - timedelta(days=1)
    return CanonicalCandle(
        candle_id=f"{timeframe}:{start_at.isoformat()}",
        timeframe=timeframe,
        state=CandleState.CONFIRMED,
        start_at=start_at,
        end_at=resolved_end,
        observed_at=max(resolved_end, AS_OF),
        trading_date=start_at.date(),
        open=Decimal("100"),
        high=Decimal("106"),
        low=Decimal("98"),
        close=Decimal("104"),
        volume=100_000,
        completion_ratio=Decimal("1"),
    )


def _developing(timeframe: MarketTimeframe, *, observed_at: datetime = AS_OF) -> CanonicalCandle:
    start_at = datetime(2026, 9, 8, 9, 15, tzinfo=IST)
    return CanonicalCandle(
        candle_id=f"{timeframe}:{start_at.isoformat()}:developing",
        timeframe=timeframe,
        state=CandleState.DEVELOPING,
        start_at=start_at,
        end_at=datetime(2026, 9, 8, 15, 30, tzinfo=IST),
        observed_at=observed_at,
        trading_date=start_at.date(),
        open=Decimal("104"),
        high=Decimal("108"),
        low=Decimal("103"),
        close=Decimal("107"),
        volume=45_000,
        completion_ratio=Decimal("0.46"),
    )


def _frame(timeframe: MarketTimeframe, *, developing: bool = False) -> TimeframeSnapshot:
    candle = _confirmed(timeframe)
    pulse = _developing(timeframe) if developing else None
    return TimeframeSnapshot(
        timeframe=timeframe,
        status=DataStatus.READY,
        source=_source(),
        confirmed_candles=(candle,),
        confirmed_through=candle.end_at,
        developing_candle=pulse,
        completion_ratio=pulse.completion_ratio if pulse else None,
    )


def _all_frames() -> tuple[TimeframeSnapshot, ...]:
    return tuple(_frame(timeframe, developing=timeframe == MarketTimeframe.DAILY) for timeframe in TIMEFRAME_ORDER)


def test_instrument_normalizes_exchange_segment_and_symbol() -> None:
    assert INSTRUMENT.exchange == "NSE"
    assert INSTRUMENT.segment == "NSE_EQ"
    assert INSTRUMENT.trading_symbol == "RADHIKAJWE"


def test_confirmed_history_rejects_developing_candle() -> None:
    developing = _developing(MarketTimeframe.DAILY)
    with pytest.raises(ValidationError, match="CONFIRMED candles only"):
        TimeframeSnapshot(
            timeframe=MarketTimeframe.DAILY,
            status=DataStatus.READY,
            source=_source(),
            confirmed_candles=(developing,),
            confirmed_through=developing.end_at,
        )


def test_developing_pulse_remains_separate_from_confirmed_anchor() -> None:
    frame = _frame(MarketTimeframe.DAILY, developing=True)
    assert frame.confirmed_candles[-1].state == CandleState.CONFIRMED
    assert frame.developing_candle is not None
    assert frame.developing_candle.state == CandleState.DEVELOPING
    assert frame.confirmed_through < frame.developing_candle.start_at


def test_confirmed_candle_requires_full_completion() -> None:
    candle = _confirmed(MarketTimeframe.HOURLY)
    with pytest.raises(ValidationError, match="completion_ratio=1"):
        candle.model_copy(update={"completion_ratio": Decimal("0.99")}).model_validate(
            candle.model_dump() | {"completion_ratio": Decimal("0.99")}
        )


def test_snapshot_requires_all_five_timeframes() -> None:
    with pytest.raises(ValidationError, match="exactly M, W, D, 1H, and 15m"):
        build_canonical_snapshot(
            instrument=INSTRUMENT,
            as_of=AS_OF,
            exchange_session_date=AS_OF.date(),
            timeframes=_all_frames()[:-1],
        )


def test_snapshot_rejects_confirmed_candle_after_as_of() -> None:
    future = _confirmed(
        MarketTimeframe.HOURLY,
        end_at=AS_OF + timedelta(hours=1),
    )
    invalid_hourly = TimeframeSnapshot(
        timeframe=MarketTimeframe.HOURLY,
        status=DataStatus.READY,
        source=_source(),
        confirmed_candles=(future,),
        confirmed_through=future.end_at,
    )
    frames = tuple(
        invalid_hourly if frame.timeframe == MarketTimeframe.HOURLY else frame
        for frame in _all_frames()
    )
    with pytest.raises(ValidationError, match="cannot close after snapshot as_of"):
        build_canonical_snapshot(
            instrument=INSTRUMENT,
            as_of=AS_OF,
            exchange_session_date=AS_OF.date(),
            timeframes=frames,
        )


def test_snapshot_rejects_future_developing_observation() -> None:
    daily = _frame(MarketTimeframe.DAILY)
    future_pulse = _developing(
        MarketTimeframe.DAILY,
        observed_at=AS_OF + timedelta(seconds=1),
    )
    invalid_daily = daily.model_copy(
        update={
            "developing_candle": future_pulse,
            "completion_ratio": future_pulse.completion_ratio,
        }
    )
    frames = tuple(
        invalid_daily if frame.timeframe == MarketTimeframe.DAILY else frame
        for frame in _all_frames()
    )
    with pytest.raises(ValidationError, match="cannot be observed after snapshot as_of"):
        build_canonical_snapshot(
            instrument=INSTRUMENT,
            as_of=AS_OF,
            exchange_session_date=AS_OF.date(),
            timeframes=frames,
        )


def test_snapshot_fingerprint_is_deterministic_and_input_order_independent() -> None:
    first = build_canonical_snapshot(
        instrument=INSTRUMENT,
        as_of=AS_OF,
        exchange_session_date=AS_OF.date(),
        timeframes=_all_frames(),
    )
    second = build_canonical_snapshot(
        instrument=INSTRUMENT,
        as_of=AS_OF,
        exchange_session_date=AS_OF.date(),
        timeframes=reversed(_all_frames()),
    )
    assert first.status == SnapshotStatus.COMPLETE
    assert first.snapshot_id == second.snapshot_id
    assert first == second


def test_snapshot_id_cannot_be_forged() -> None:
    snapshot = build_canonical_snapshot(
        instrument=INSTRUMENT,
        as_of=AS_OF,
        exchange_session_date=AS_OF.date(),
        timeframes=_all_frames(),
    )
    with pytest.raises(ValidationError, match="does not match canonical snapshot content"):
        CanonicalMarketSnapshot.model_validate(snapshot.model_dump() | {"snapshot_id": "0" * 64})


def test_contracts_are_immutable() -> None:
    snapshot = build_canonical_snapshot(
        instrument=INSTRUMENT,
        as_of=AS_OF,
        exchange_session_date=AS_OF.date(),
        timeframes=_all_frames(),
    )
    with pytest.raises(ValidationError, match="frozen"):
        snapshot.status = SnapshotStatus.PARTIAL  # type: ignore[misc]
