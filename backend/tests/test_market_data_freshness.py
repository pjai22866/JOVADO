from datetime import datetime
from zoneinfo import ZoneInfo

from app.services.market_data_freshness import _scheduled_refresh_pending, latest_completed_market_date


IST = ZoneInfo("Asia/Kolkata")


def test_latest_completed_session_uses_friday_during_weekend():
    completed, note = latest_completed_market_date(datetime(2026, 10, 18, 12, 0, tzinfo=IST))

    assert completed is not None
    assert completed.isoformat() == "2026-10-16"
    assert note is None


def test_regular_session_is_waiting_for_scheduled_eod_retry_after_close():
    now = datetime(2026, 10, 19, 16, 49, tzinfo=IST)
    completed, _ = latest_completed_market_date(now)

    assert completed is not None
    assert completed.isoformat() == "2026-10-19"
    assert _scheduled_refresh_pending(now, completed) is True


def test_refresh_is_not_marked_pending_after_scheduled_retry_time():
    now = datetime(2026, 10, 19, 18, 45, tzinfo=IST)
    completed, _ = latest_completed_market_date(now)

    assert completed is not None
    assert _scheduled_refresh_pending(now, completed) is False
