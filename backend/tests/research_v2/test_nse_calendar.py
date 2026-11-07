from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.domains.research_v2.calendar import SessionKind
from app.domains.research_v2.contracts import MarketTimeframe
from app.domains.research_v2.nse_calendar import (
    build_nse_capital_market_calendar,
    nse_capital_market_manifest,
)
from app.main import app

IST = ZoneInfo("Asia/Kolkata")


def test_2026_manifest_uses_trading_holidays_not_settlement_only_holidays() -> None:
    manifest = nse_capital_market_manifest(2026)
    holiday_dates = {holiday.trading_date for holiday in manifest.holidays}

    assert len(holiday_dates) == 16
    assert date(2026, 1, 15) in holiday_dates
    assert date(2026, 1, 26) in holiday_dates
    assert date(2026, 9, 14) in holiday_dates
    assert date(2026, 4, 1) not in holiday_dates  # settlement holiday, trading remains open
    assert date(2026, 8, 26) not in holiday_dates  # settlement holiday, trading remains open


def test_month_open_uses_first_actual_session_when_calendar_first_is_closed() -> None:
    calendar = build_nse_capital_market_calendar(2026)
    may = calendar.period_window(MarketTimeframe.MONTHLY, date(2026, 5, 12))

    assert may.calendar_start_date == date(2026, 5, 1)
    assert may.start_at == datetime(2026, 5, 4, 9, 15, tzinfo=IST)
    assert may.sessions[0].trading_date == date(2026, 5, 4)


def test_month_close_uses_last_actual_session_when_calendar_end_is_closed() -> None:
    calendar = build_nse_capital_market_calendar(2026)
    march = calendar.period_window(MarketTimeframe.MONTHLY, date(2026, 3, 12))

    assert march.calendar_end_date == date(2026, 3, 31)
    assert march.end_at == datetime(2026, 3, 30, 15, 30, tzinfo=IST)
    assert march.sessions[-1].trading_date == date(2026, 3, 30)


def test_union_budget_sunday_is_an_actual_special_trading_session() -> None:
    calendar = build_nse_capital_market_calendar(2026)
    session = calendar.session_for(date(2026, 2, 1))

    assert session is not None
    assert session.kind == SessionKind.SPECIAL
    assert session.opens_at == datetime(2026, 2, 1, 9, 15, tzinfo=IST)
    assert session.closes_at == datetime(2026, 2, 1, 15, 30, tzinfo=IST)


def test_muhurat_session_uses_verified_exchange_hours() -> None:
    calendar = build_nse_capital_market_calendar(2026)
    period = calendar.period_window(MarketTimeframe.WEEKLY, date(2026, 11, 6))

    assert period.pending_special_session_dates == ()
    session = calendar.session_for(date(2026, 11, 8))
    assert session.opens_at == datetime(2026, 11, 8, 14, 20, tzinfo=IST)
    assert session.closes_at == datetime(2026, 11, 8, 15, 30, tzinfo=IST)


def test_session_clock_respects_holiday_and_special_sunday() -> None:
    calendar = build_nse_capital_market_calendar(2026)

    assert not calendar.is_open_at(datetime(2026, 9, 14, 11, 0, tzinfo=IST))
    assert calendar.is_open_at(datetime(2026, 2, 1, 11, 0, tzinfo=IST))


def test_calendar_manifest_endpoint_exposes_sources_and_pending_session() -> None:
    response = TestClient(app).get("/api/v1/chart-intelligence/calendar/2026")

    assert response.status_code == 200
    payload = response.json()
    assert payload["schedule_version"].startswith("NSE-CM-2026-")
    assert len(payload["holidays"]) == 16
    assert payload["pending_special_sessions"] == []
    assert any(session["trading_date"] == "2026-11-08" for session in payload["special_sessions"])
    assert all(source.startswith("https://") for source in payload["source_refs"])


def test_unverified_calendar_year_fails_closed() -> None:
    response = TestClient(app).get("/api/v1/chart-intelligence/calendar/2027")

    assert response.status_code == 404
    assert "unavailable" in response.json()["detail"]
