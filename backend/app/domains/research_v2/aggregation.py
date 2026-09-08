from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Iterable

from app.domains.research_v2.calendar import ExchangeCalendar, PeriodWindow
from app.domains.research_v2.contracts import CandleState, CanonicalCandle, MarketTimeframe


def _validated_daily_constituents(
    *,
    period: PeriodWindow,
    daily_candles: Iterable[CanonicalCandle],
    observed_at: datetime,
    final: bool,
) -> tuple[CanonicalCandle, ...]:
    candles = tuple(sorted(daily_candles, key=lambda candle: candle.trading_date))
    if not candles:
        raise ValueError("higher-timeframe aggregation requires Daily candles")
    if any(candle.timeframe != MarketTimeframe.DAILY for candle in candles):
        raise ValueError("higher-timeframe aggregation accepts Daily candles only")
    dates = tuple(candle.trading_date for candle in candles)
    if len(dates) != len(set(dates)):
        raise ValueError("one Daily candle per exchange session is required")
    if any(candle.observed_at > observed_at for candle in candles):
        raise ValueError("constituent candle cannot be observed after aggregation as_of")

    started_sessions = tuple(
        session.trading_date for session in period.sessions if session.opens_at <= observed_at
    )
    expected_dates = tuple(session.trading_date for session in period.sessions) if final else started_sessions
    if dates != expected_dates:
        raise ValueError("Daily constituents must match every started exchange session exactly")

    developing_positions = [
        index for index, candle in enumerate(candles) if candle.state == CandleState.DEVELOPING
    ]
    if final and developing_positions:
        raise ValueError("confirmed higher-timeframe candle requires confirmed Daily constituents")
    if len(developing_positions) > 1 or (
        developing_positions and developing_positions[0] != len(candles) - 1
    ):
        raise ValueError("only the latest Daily constituent may be developing")
    return candles


def _aggregate_values(
    candles: tuple[CanonicalCandle, ...],
) -> tuple[Decimal, Decimal, Decimal, Decimal, int | None, int | None]:
    volume = (
        sum(candle.volume for candle in candles if candle.volume is not None)
        if all(candle.volume is not None for candle in candles)
        else None
    )
    return (
        candles[0].open,
        max(candle.high for candle in candles),
        min(candle.low for candle in candles),
        candles[-1].close,
        volume,
        candles[-1].open_interest,
    )


def build_developing_higher_timeframe_candle(
    *,
    instrument_id: str,
    timeframe: MarketTimeframe,
    anchor_date: date,
    daily_candles: Iterable[CanonicalCandle],
    observed_at: datetime,
    calendar: ExchangeCalendar,
) -> CanonicalCandle:
    """Aggregate the current Weekly/Monthly bar without confirming it early."""

    if timeframe not in {MarketTimeframe.WEEKLY, MarketTimeframe.MONTHLY}:
        raise ValueError("developing higher-timeframe aggregation supports W and M only")
    period = calendar.period_window(timeframe, anchor_date)
    if observed_at < period.start_at or observed_at >= period.end_at:
        raise ValueError("developing aggregation requires as_of inside the open period")
    candles = _validated_daily_constituents(
        period=period,
        daily_candles=daily_candles,
        observed_at=observed_at,
        final=False,
    )
    open_price, high, low, close, volume, open_interest = _aggregate_values(candles)
    return CanonicalCandle(
        candle_id=f"{instrument_id}:{timeframe}:{period.calendar_start_date.isoformat()}",
        timeframe=timeframe,
        state=CandleState.DEVELOPING,
        start_at=period.start_at,
        end_at=period.end_at,
        observed_at=observed_at,
        trading_date=period.calendar_start_date,
        open=open_price,
        high=high,
        low=low,
        close=close,
        volume=volume,
        open_interest=open_interest,
        completion_ratio=(
            None
            if period.pending_special_session_dates
            else calendar.completion_ratio(period, observed_at)
        ),
    )


def build_confirmed_higher_timeframe_candle(
    *,
    instrument_id: str,
    timeframe: MarketTimeframe,
    anchor_date: date,
    daily_candles: Iterable[CanonicalCandle],
    observed_at: datetime,
    calendar: ExchangeCalendar,
) -> CanonicalCandle:
    """Promote a Weekly/Monthly aggregate only after its final exchange close."""

    if timeframe not in {MarketTimeframe.WEEKLY, MarketTimeframe.MONTHLY}:
        raise ValueError("confirmed higher-timeframe aggregation supports W and M only")
    period = calendar.period_window(timeframe, anchor_date)
    if period.pending_special_session_dates:
        raise ValueError("higher-timeframe candle cannot confirm while special-session timings are pending")
    if observed_at < period.end_at:
        raise ValueError("higher-timeframe candle cannot be confirmed before period close")
    candles = _validated_daily_constituents(
        period=period,
        daily_candles=daily_candles,
        observed_at=observed_at,
        final=True,
    )
    open_price, high, low, close, volume, open_interest = _aggregate_values(candles)
    return CanonicalCandle(
        candle_id=f"{instrument_id}:{timeframe}:{period.calendar_start_date.isoformat()}",
        timeframe=timeframe,
        state=CandleState.CONFIRMED,
        start_at=period.start_at,
        end_at=period.end_at,
        observed_at=observed_at,
        trading_date=period.calendar_start_date,
        open=open_price,
        high=high,
        low=low,
        close=close,
        volume=volume,
        open_interest=open_interest,
        completion_ratio=Decimal("1"),
    )
