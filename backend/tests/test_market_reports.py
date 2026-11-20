from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.services import market_reports


def _rows(days: int, as_of: str = "2026-09-29"):
    return {
        "window_days": days,
        "source": "confirmed closes",
        "sectors": [
            {"days": days, "as_of_date": as_of, "index_name": "Nifty Auto", "outperformance_pct": 2.5, "outperform_streak_days": 3},
            {"days": days, "as_of_date": as_of, "index_name": "Nifty Bank", "outperformance_pct": 0.8, "outperform_streak_days": 2},
            {"days": days, "as_of_date": as_of, "index_name": "Nifty IT", "outperformance_pct": -0.4, "outperform_streak_days": 0},
            {"days": days, "as_of_date": as_of, "index_name": "Nifty Pharma", "outperformance_pct": -1.2, "outperform_streak_days": 0},
        ],
    }


def test_daily_report_keeps_each_requested_window_and_uses_20d_as_primary(monkeypatch):
    monkeypatch.setattr(market_reports, "get_sector_relative_strength", _rows)

    report = market_reports.build_market_report(
        "daily",
        generated_at=datetime(2026, 9, 29, 18, 45, tzinfo=ZoneInfo("Asia/Kolkata")),
    )

    assert [window["days"] for window in report["windows"]] == [5, 10, 15, 20]
    assert report["basis"]["primary_window_days"] == 20
    assert report["primary_leaders"][0]["index_name"] == "Nifty Auto"
    assert report["primary_laggards"][0]["index_name"] == "Nifty Pharma"
    assert report["status"] == "COMPLETED"


def test_report_is_honest_when_a_window_is_unavailable(monkeypatch):
    def mixed(days: int):
        return {"error": "official history unavailable"} if days == 15 else _rows(days)

    monkeypatch.setattr(market_reports, "get_sector_relative_strength", mixed)

    report = market_reports.build_market_report("daily", market_date=date(2026, 9, 29))

    fifteen_day = next(window for window in report["windows"] if window["days"] == 15)
    assert report["status"] == "PARTIAL"
    assert fifteen_day["available"] is False
    assert fifteen_day["leaders"] == []


def test_report_can_keep_the_confirmed_source_date_on_a_later_catch_up_run(monkeypatch):
    monkeypatch.setattr(market_reports, "get_sector_relative_strength", lambda days: _rows(days, "2026-10-16"))

    report = market_reports.build_market_report(
        "daily",
        generated_at=datetime(2026, 10, 19, 18, 45, tzinfo=ZoneInfo("Asia/Kolkata")),
        market_date=date(2026, 10, 16),
    )

    assert report["market_date"] == "2026-10-16"

def test_weekly_report_uses_market_session_and_rejects_short_or_stale_windows(monkeypatch):
    def rows(days):
        payload = _rows(days, "2026-11-20")
        for row in payload["sectors"]:
            if days == 60:
                row["days"] = 5
            if days == 120:
                row["as_of_date"] = "2026-11-19"
        return payload

    monkeypatch.setattr(market_reports, "get_sector_relative_strength", rows)
    report = market_reports.build_market_report(
        "weekly", generated_at=datetime(2026, 11, 21, 10, tzinfo=ZoneInfo("Asia/Kolkata")),
    )
    assert report["market_date"] == "2026-11-20"
    assert report["status"] == "PARTIAL"
    assert [window["available"] for window in report["windows"]] == [True, False, False]
