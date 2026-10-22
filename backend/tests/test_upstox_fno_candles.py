from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.engines.data.jobs.upstox_fno_candles import _current_session_bars
from app.engines.data.jobs import upstox_fno_candles as job


IST = ZoneInfo("Asia/Kolkata")


def _bar(timestamp: datetime) -> dict:
    return {"ts": timestamp, "open": 1, "high": 2, "low": 1, "close": 2, "volume": 100}


def test_current_session_bars_keeps_only_target_session_and_deduplicates_timestamp():
    target = date(2026, 9, 30)
    timestamp = datetime(2026, 9, 30, 9, 15, tzinfo=IST)
    bars = _current_session_bars(
        [
            _bar(datetime(2026, 9, 29, 15, 15, tzinfo=IST)),
            _bar(timestamp),
            {**_bar(timestamp), "close": 3},
        ],
        target,
    )

    assert len(bars) == 1
    assert bars[0]["close"] == 3


def test_current_session_bars_rejects_timestamp_without_timezone():
    with pytest.raises(ValueError, match="timezone"):
        _current_session_bars([_bar(datetime(2026, 9, 30, 9, 15))], date(2026, 9, 30))


def test_historical_catchup_uses_requested_completed_date(monkeypatch):
    called = []
    monkeypatch.setattr(job, "fetch_historical_candles", lambda *args: called.append(args) or [])
    monkeypatch.setattr(job, "fetch_intraday_candles", lambda *args: pytest.fail("must not fetch today's incomplete session"))
    day = date(2026, 10, 21)
    job._fetch_with_retry(None, "key", "minutes", "15", historical_date=day)
    assert called[0][-2:] == (day, day)
