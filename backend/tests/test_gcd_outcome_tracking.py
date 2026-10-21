from datetime import date, timedelta
from types import SimpleNamespace

from app.engines.data.jobs.track_gcd_cycle_outcomes import _follow_through


def _record(anchor: date, direction: str = "bullish"):
    return SimpleNamespace(
        calendar_anchor=anchor,
        direction=direction,
        window_sessions=15,
        status="SCHEDULED",
        source_as_of=anchor,
        entry_date=None,
        exit_date=None,
        entry_close=None,
        exit_close=None,
        raw_return_pct=None,
        directed_return_pct=None,
        maximum_adverse_pct=None,
        outcome=None,
    )


def _prices(anchor: date, closes: list[float]):
    return [
        SimpleNamespace(date=anchor + timedelta(days=index), close=close, low=close - 1, high=close + 1)
        for index, close in enumerate(closes)
    ]


def test_live_gcd_tracker_waits_until_all_fifteen_stored_sessions_are_available():
    anchor = date(2026, 10, 1)
    record = _record(anchor)

    _follow_through(record, _prices(anchor, [100 + index for index in range(10)]), anchor + timedelta(days=9))

    assert record.status == "TRACKING"
    assert record.entry_date == anchor
    assert record.exit_date is None


def test_live_gcd_tracker_saves_factual_completed_outcome_without_changing_evidence():
    anchor = date(2026, 10, 1)
    record = _record(anchor)

    _follow_through(record, _prices(anchor, [100 + index for index in range(15)]), anchor + timedelta(days=14))

    assert record.status == "COMPLETED"
    assert record.exit_date == anchor + timedelta(days=14)
    assert record.directed_return_pct == 14.0
    assert record.outcome == "CLEAN"
