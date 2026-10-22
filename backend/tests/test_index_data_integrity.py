from datetime import date, datetime, timezone

from app.engines.data.upstox.quotes import quote_timestamp
from app.services.index_data_integrity import is_session
from app.engines.research.all_index import aligned_live_quotes


def test_calendar_rejects_carried_forward_holiday_and_weekend():
    assert not is_session(date(2026, 10, 20))
    assert not is_session(date(2026, 10, 17))
    assert is_session(date(2026, 10, 21))


def test_calendar_keeps_special_session():
    assert is_session(date(2026, 2, 1))


def test_provider_timestamp_never_fabricated():
    assert quote_timestamp(None) is None
    assert quote_timestamp("bad date") is None
    assert quote_timestamp("2026-10-22T09:15:00") is None
    expected = datetime(2026, 10, 22, 4, 0, tzinfo=timezone.utc)
    assert quote_timestamp(expected.timestamp() * 1000) == expected
    assert quote_timestamp("2026-10-22T09:30:00+05:30") == expected


def test_live_comparison_rejects_delayed_or_missing_provider_times():
    now = datetime.now(timezone.utc).isoformat()
    quote = {"source": "UPSTOX", "stale": False, "quote_time": now}
    assert aligned_live_quotes(quote, quote)
    assert not aligned_live_quotes({**quote, "source": "YAHOO_DELAYED"}, quote)
    assert not aligned_live_quotes({**quote, "quote_time": None}, quote)
    assert not aligned_live_quotes({**quote, "quote_time": "2026-01-01T00:00:00Z"}, quote)
