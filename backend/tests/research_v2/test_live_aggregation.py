from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.domains.research_v2.aggregation import (
    build_confirmed_higher_timeframe_candle,
    build_developing_higher_timeframe_candle,
)
from app.domains.research_v2.calendar import ExchangeCalendar, ExchangeSession
from app.domains.research_v2.contracts import CandleState, CanonicalCandle, MarketTimeframe
from app.domains.research_v2.normalizers.upstox import normalize_upstox_candle_row


IST = ZoneInfo("Asia/Kolkata")
INSTRUMENT_ID = "NSE_EQ|INE848E01016"


def _at(day: date, value: time) -> datetime:
    return datetime.combine(day, value, tzinfo=IST)


def _calendar() -> ExchangeCalendar:
    # Wednesday is deliberately absent: explicit schedules handle holidays.
    dates = (date(2026, 9, 7), date(2026, 9, 8), date(2026, 9, 10), date(2026, 9, 11))
    return ExchangeCalendar(
        schedule_version="fixture-nse-2026-w37-v1",
        source="fixture",
        coverage_start=date(2026, 9, 7),
        coverage_end=date(2026, 9, 13),
        sessions=tuple(
            ExchangeSession(
                trading_date=day,
                opens_at=_at(day, time(9, 15)),
                closes_at=_at(day, time(15, 30)),
            )
            for day in dates
        ),
    )


def _month_calendar() -> ExchangeCalendar:
    coverage_start = date(2026, 9, 1)
    coverage_end = date(2026, 9, 30)
    sessions = []
    day = coverage_start
    while day <= coverage_end:
        if day.weekday() < 5:
            sessions.append(
                ExchangeSession(
                    trading_date=day,
                    opens_at=_at(day, time(9, 15)),
                    closes_at=_at(day, time(15, 30)),
                )
            )
        day = date.fromordinal(day.toordinal() + 1)
    return ExchangeCalendar(
        schedule_version="fixture-nse-2026-09-v1",
        source="fixture",
        coverage_start=coverage_start,
        coverage_end=coverage_end,
        sessions=tuple(sessions),
    )


def _daily(
    day: date,
    *,
    open_price: str,
    high: str,
    low: str,
    close: str,
    volume: int | None,
    state: CandleState = CandleState.CONFIRMED,
    observed_at: datetime | None = None,
    open_interest: int | None = None,
) -> CanonicalCandle:
    end = _at(day, time(15, 30))
    resolved_observed = observed_at or end
    return CanonicalCandle(
        candle_id=f"D:{day.isoformat()}",
        timeframe=MarketTimeframe.DAILY,
        state=state,
        start_at=_at(day, time(9, 15)),
        end_at=end,
        observed_at=resolved_observed,
        trading_date=day,
        open=Decimal(open_price),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume=volume,
        open_interest=open_interest,
        completion_ratio=Decimal("1") if state == CandleState.CONFIRMED else Decimal("0.44"),
    )


def test_weekly_candle_updates_without_becoming_confirmed() -> None:
    calendar = _calendar()
    monday = _daily(
        date(2026, 9, 7), open_price="100", high="106", low="98", close="104", volume=100_000
    )
    tuesday_noon = datetime(2026, 9, 8, 12, 0, tzinfo=IST)
    tuesday = _daily(
        date(2026, 9, 8),
        open_price="104",
        high="110",
        low="102",
        close="109",
        volume=70_000,
        state=CandleState.DEVELOPING,
        observed_at=tuesday_noon,
    )
    weekly = build_developing_higher_timeframe_candle(
        instrument_id=INSTRUMENT_ID,
        timeframe=MarketTimeframe.WEEKLY,
        anchor_date=tuesday.trading_date,
        daily_candles=(monday, tuesday),
        observed_at=tuesday_noon,
        calendar=calendar,
    )
    assert weekly.state == CandleState.DEVELOPING
    assert (weekly.open, weekly.high, weekly.low, weekly.close) == (
        Decimal("100"),
        Decimal("110"),
        Decimal("98"),
        Decimal("109"),
    )
    assert weekly.volume == 170_000
    assert Decimal("0") < weekly.completion_ratio < Decimal("1")
    assert weekly.trading_date == date(2026, 9, 7)
    assert weekly.end_at == _at(date(2026, 9, 11), time(15, 30))


def test_new_session_updates_weekly_high_low_close_and_volume_but_not_open() -> None:
    calendar = _calendar()
    thursday_noon = datetime(2026, 9, 10, 12, 0, tzinfo=IST)
    candles = (
        _daily(date(2026, 9, 7), open_price="100", high="106", low="98", close="104", volume=100_000),
        _daily(date(2026, 9, 8), open_price="104", high="110", low="102", close="109", volume=120_000),
        _daily(
            date(2026, 9, 10),
            open_price="109",
            high="111",
            low="96",
            close="99",
            volume=80_000,
            state=CandleState.DEVELOPING,
            observed_at=thursday_noon,
        ),
    )
    weekly = build_developing_higher_timeframe_candle(
        instrument_id=INSTRUMENT_ID,
        timeframe=MarketTimeframe.WEEKLY,
        anchor_date=date(2026, 9, 10),
        daily_candles=candles,
        observed_at=thursday_noon,
        calendar=calendar,
    )
    assert (weekly.open, weekly.high, weekly.low, weekly.close, weekly.volume) == (
        Decimal("100"),
        Decimal("111"),
        Decimal("96"),
        Decimal("99"),
        300_000,
    )


def test_schedule_ratio_does_not_count_holiday_as_a_session() -> None:
    calendar = _calendar()
    period = calendar.period_window(MarketTimeframe.WEEKLY, date(2026, 9, 10))
    observed_at = datetime(2026, 9, 10, 12, 0, tzinfo=IST)
    assert len(period.sessions) == 4
    assert calendar.sessions_elapsed(period, observed_at) == 3
    assert calendar.completion_ratio(period, observed_at) == Decimal("0.610000")


def test_weekly_cannot_confirm_before_final_exchange_close() -> None:
    calendar = _calendar()
    candles = (
        _daily(date(2026, 9, 7), open_price="100", high="106", low="98", close="104", volume=1),
        _daily(date(2026, 9, 8), open_price="104", high="110", low="102", close="109", volume=1),
    )
    with pytest.raises(ValueError, match="cannot be confirmed before period close"):
        build_confirmed_higher_timeframe_candle(
            instrument_id=INSTRUMENT_ID,
            timeframe=MarketTimeframe.WEEKLY,
            anchor_date=date(2026, 9, 8),
            daily_candles=candles,
            observed_at=datetime(2026, 9, 8, 16, 0, tzinfo=IST),
            calendar=calendar,
        )


def test_incomplete_calendar_cannot_define_a_false_month_end() -> None:
    calendar = _calendar()
    with pytest.raises(ValueError, match="does not contain required period"):
        calendar.period_window(MarketTimeframe.MONTHLY, date(2026, 9, 8))


def test_monthly_candle_develops_from_every_started_session() -> None:
    calendar = _month_calendar()
    observed_at = datetime(2026, 9, 10, 12, 0, tzinfo=IST)
    started = tuple(session for session in calendar.sessions if session.opens_at <= observed_at)
    candles = tuple(
        _daily(
            session.trading_date,
            open_price="100" if index == 0 else str(101 + index),
            high=str(105 + index),
            low=str(99 - index),
            close=str(102 + index),
            volume=100,
            state=CandleState.DEVELOPING if index == len(started) - 1 else CandleState.CONFIRMED,
            observed_at=observed_at if index == len(started) - 1 else None,
        )
        for index, session in enumerate(started)
    )
    monthly = build_developing_higher_timeframe_candle(
        instrument_id=INSTRUMENT_ID,
        timeframe=MarketTimeframe.MONTHLY,
        anchor_date=date(2026, 9, 10),
        daily_candles=candles,
        observed_at=observed_at,
        calendar=calendar,
    )
    assert monthly.state == CandleState.DEVELOPING
    assert monthly.trading_date == date(2026, 9, 1)
    assert monthly.open == Decimal("100")
    assert monthly.close == candles[-1].close
    assert monthly.end_at == _at(date(2026, 9, 30), time(15, 30))
    assert monthly.volume == len(candles) * 100


def test_month_period_keeps_calendar_boundaries_and_exchange_session_boundaries() -> None:
    calendar = _month_calendar()
    period = calendar.period_window(MarketTimeframe.MONTHLY, date(2026, 9, 10))
    assert period.calendar_start_date == date(2026, 9, 1)
    assert period.calendar_end_date == date(2026, 9, 30)
    assert period.start_at == _at(date(2026, 9, 1), time(9, 15))
    assert period.end_at == _at(date(2026, 9, 30), time(15, 30))


def test_weekly_confirms_after_final_exchange_session() -> None:
    calendar = _calendar()
    candles = tuple(
        _daily(
            session.trading_date,
            open_price="100",
            high=str(105 + index),
            low=str(99 - index),
            close=str(102 + index),
            volume=100 + index,
            open_interest=1_000 + index,
        )
        for index, session in enumerate(calendar.sessions)
    )
    weekly = build_confirmed_higher_timeframe_candle(
        instrument_id=INSTRUMENT_ID,
        timeframe=MarketTimeframe.WEEKLY,
        anchor_date=date(2026, 9, 11),
        daily_candles=candles,
        observed_at=datetime(2026, 9, 11, 15, 31, tzinfo=IST),
        calendar=calendar,
    )
    assert weekly.state == CandleState.CONFIRMED
    assert weekly.completion_ratio == Decimal("1")
    assert weekly.volume == 406
    assert weekly.open_interest == 1_003


def test_weekly_cannot_confirm_while_special_session_timing_is_pending() -> None:
    calendar = ExchangeCalendar(
        schedule_version="fixture-pending-special-v1",
        source="fixture",
        coverage_start=date(2026, 9, 7),
        coverage_end=date(2026, 9, 13),
        sessions=_calendar().sessions,
        pending_special_session_dates=(date(2026, 9, 13),),
    )
    candles = tuple(
        _daily(
            session.trading_date,
            open_price="100",
            high="105",
            low="99",
            close="102",
            volume=100,
        )
        for session in calendar.sessions
    )

    with pytest.raises(ValueError, match="special-session timings are pending"):
        build_confirmed_higher_timeframe_candle(
            instrument_id=INSTRUMENT_ID,
            timeframe=MarketTimeframe.WEEKLY,
            anchor_date=date(2026, 9, 11),
            daily_candles=candles,
            observed_at=datetime(2026, 9, 13, 20, 0, tzinfo=IST),
            calendar=calendar,
        )


def test_missing_volume_stays_missing_instead_of_becoming_zero() -> None:
    calendar = _calendar()
    observed_at = datetime(2026, 9, 8, 12, 0, tzinfo=IST)
    weekly = build_developing_higher_timeframe_candle(
        instrument_id=INSTRUMENT_ID,
        timeframe=MarketTimeframe.WEEKLY,
        anchor_date=date(2026, 9, 8),
        daily_candles=(
            _daily(date(2026, 9, 7), open_price="100", high="105", low="99", close="104", volume=None),
            _daily(
                date(2026, 9, 8),
                open_price="104",
                high="106",
                low="103",
                close="105",
                volume=50,
                state=CandleState.DEVELOPING,
                observed_at=observed_at,
            ),
        ),
        observed_at=observed_at,
        calendar=calendar,
    )
    assert weekly.volume is None


def test_upstox_row_normalizes_documented_ohlcv_oi_order() -> None:
    day = date(2026, 9, 7)
    candle = normalize_upstox_candle_row(
        ["2026-09-07T09:15:00+05:30", 100, 106, 98, 104, 123456, 789],
        instrument_key=INSTRUMENT_ID,
        timeframe=MarketTimeframe.DAILY,
        state=CandleState.CONFIRMED,
        period_start=_at(day, time(9, 15)),
        period_end=_at(day, time(15, 30)),
        observed_at=_at(day, time(15, 31)),
        trading_date=day,
        completion_ratio=Decimal("1"),
    )
    assert candle.provider_timestamp == _at(day, time(9, 15))
    assert (candle.open, candle.high, candle.low, candle.close) == (
        Decimal("100"),
        Decimal("106"),
        Decimal("98"),
        Decimal("104"),
    )
    assert candle.volume == 123_456
    assert candle.open_interest == 789


def test_upstox_row_requires_exact_documented_shape() -> None:
    day = date(2026, 9, 7)
    with pytest.raises(ValueError, match="must contain timestamp"):
        normalize_upstox_candle_row(
            ["2026-09-07T09:15:00+05:30", 100, 106, 98, 104, 123456],
            instrument_key=INSTRUMENT_ID,
            timeframe=MarketTimeframe.DAILY,
            state=CandleState.CONFIRMED,
            period_start=_at(day, time(9, 15)),
            period_end=_at(day, time(15, 30)),
            observed_at=_at(day, time(15, 31)),
            trading_date=day,
            completion_ratio=Decimal("1"),
        )
