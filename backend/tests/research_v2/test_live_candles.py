from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from app.domains.chart_intelligence.contracts import Timeframe
from app.domains.research_v2.contracts import MarketTimeframe
from app.domains.research_v2.live_candles import (
    LivePulseStatus,
    build_higher_timeframe_live_response,
    build_intraday_live_response,
)
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.integrations.market_data.upstox import UpstoxObservationBatch
from app.integrations.market_data.upstox_live import UpstoxLiveCandleService

IST = ZoneInfo("Asia/Kolkata")
INSTRUMENT_KEY = "NSE_EQ|INE002A01018"


def _at(day: date, clock: time) -> datetime:
    return datetime.combine(day, clock, tzinfo=IST)


def _row(day: date, clock: time, *, close: float, high: float = 106, low: float = 98, volume: int = 100):
    return (_at(day, clock).isoformat(), 100, high, low, close, volume, 1_000)


def test_fifteen_minute_response_selects_only_the_open_provider_bar() -> None:
    day = date(2026, 9, 8)
    response = build_intraday_live_response(
        symbol="RELIANCE",
        instrument_key=INSTRUMENT_KEY,
        timeframe=MarketTimeframe.FIFTEEN_MINUTES,
        rows=(
            _row(day, time(10, 0), close=101),
            _row(day, time(10, 15), close=103),
        ),
        observed_at=_at(day, time(10, 22)),
    )

    assert response.status == LivePulseStatus.DEVELOPING
    assert response.developing_candle is not None
    assert response.developing_candle.time == _at(day, time(10, 30))
    assert response.developing_candle.close == 103
    assert "excluded_from_confirmed_decisions" in response.quality_flags


def test_daily_response_returns_no_developing_bar_after_market_close() -> None:
    day = date(2026, 9, 8)
    response = build_intraday_live_response(
        symbol="RELIANCE",
        instrument_key=INSTRUMENT_KEY,
        timeframe=MarketTimeframe.DAILY,
        rows=(_row(day, time(0), close=103),),
        observed_at=_at(day, time(15, 36)),
    )

    assert response.status == LivePulseStatus.MARKET_CLOSED
    assert response.developing_candle is None


def test_monthly_preview_keeps_first_and_last_calendar_dates() -> None:
    response = build_higher_timeframe_live_response(
        symbol="RELIANCE",
        instrument_key=INSTRUMENT_KEY,
        timeframe=MarketTimeframe.MONTHLY,
        daily_rows=(
            _row(date(2026, 9, 1), time(0), close=104, high=105, low=99, volume=100),
            _row(date(2026, 9, 2), time(0), close=108, high=110, low=102, volume=200),
            _row(date(2026, 9, 8), time(0), close=107, high=109, low=101, volume=300),
        ),
        observed_at=_at(date(2026, 9, 8), time(12)),
        calendar=build_nse_capital_market_calendar(2026),
    )

    assert response.status == LivePulseStatus.DEVELOPING
    assert response.period is not None
    assert response.period.calendar_start_date == date(2026, 9, 1)
    assert response.period.calendar_end_date == date(2026, 9, 30)
    assert response.period.actual_first_session == date(2026, 9, 1)
    assert response.period.actual_latest_session == date(2026, 9, 8)
    assert response.developing_candle is not None
    assert response.developing_candle.open == 100
    assert response.developing_candle.high == 110
    assert response.developing_candle.low == 99
    assert response.developing_candle.close == 107
    assert response.developing_candle.volume == 600


def test_monthly_preview_opens_on_first_actual_session_after_first_day_holiday() -> None:
    response = build_higher_timeframe_live_response(
        symbol="RELIANCE",
        instrument_key=INSTRUMENT_KEY,
        timeframe=MarketTimeframe.MONTHLY,
        daily_rows=(
            _row(date(2026, 5, 4), time(0), close=104, high=105, low=99),
            _row(date(2026, 5, 5), time(0), close=108, high=110, low=102),
        ),
        observed_at=_at(date(2026, 5, 5), time(12)),
        calendar=build_nse_capital_market_calendar(2026),
    )

    assert response.period is not None
    assert response.period.calendar_start_date == date(2026, 5, 1)
    assert response.period.actual_first_session == date(2026, 5, 4)
    assert response.developing_candle is not None
    assert response.developing_candle.open == 100


def test_monthly_preview_closes_after_last_actual_session_before_end_holiday() -> None:
    response = build_higher_timeframe_live_response(
        symbol="RELIANCE",
        instrument_key=INSTRUMENT_KEY,
        timeframe=MarketTimeframe.MONTHLY,
        daily_rows=(_row(date(2026, 3, 30), time(0), close=107),),
        observed_at=_at(date(2026, 3, 30), time(15, 31)),
        calendar=build_nse_capital_market_calendar(2026),
    )

    assert response.status == LivePulseStatus.MARKET_CLOSED
    assert response.period is not None
    assert response.period.calendar_end_date == date(2026, 3, 31)
    assert response.period.expected_close_at == _at(date(2026, 3, 30), time(15, 30))
    assert response.developing_candle is None


def test_weekly_preview_stops_after_regular_friday_boundary() -> None:
    response = build_higher_timeframe_live_response(
        symbol="RELIANCE",
        instrument_key=INSTRUMENT_KEY,
        timeframe=MarketTimeframe.WEEKLY,
        daily_rows=(_row(date(2026, 9, 11), time(0), close=107),),
        observed_at=_at(date(2026, 9, 11), time(15, 31)),
        calendar=build_nse_capital_market_calendar(2026),
    )

    assert response.status == LivePulseStatus.MARKET_CLOSED
    assert response.developing_candle is None


@dataclass
class _FakeClient:
    historical: UpstoxObservationBatch
    intraday: UpstoxObservationBatch

    def fetch_historical(self, **_kwargs) -> UpstoxObservationBatch:
        return self.historical

    def fetch_intraday(self, **_kwargs) -> UpstoxObservationBatch:
        return self.intraday


def test_service_prefers_intraday_daily_row_when_provider_repeats_today() -> None:
    observed_at = _at(date(2026, 9, 8), time(12))
    service = UpstoxLiveCandleService(
        _FakeClient(
            historical=UpstoxObservationBatch(
                rows=(
                    _row(date(2026, 9, 7), time(0), close=101),
                    _row(date(2026, 9, 8), time(0), close=102),
                ),
                retrieved_at=observed_at,
            ),
            intraday=UpstoxObservationBatch(
                rows=(_row(date(2026, 9, 8), time(0), close=105),),
                retrieved_at=observed_at,
            ),
        )
    )

    response = service.fetch(
        symbol="RELIANCE",
        instrument_key=INSTRUMENT_KEY,
        timeframe=MarketTimeframe.WEEKLY,
        requested_at=observed_at,
    )

    assert response.developing_candle is not None
    assert response.developing_candle.close == 105
    assert "duplicate_trading_date:1" in response.quality_flags
