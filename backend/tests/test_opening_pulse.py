from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

from app.services import opening_pulse as pulse


def test_opening_calculations_and_coverage():
    bar = pulse.opening_bar({"open": 24937, "high": 24942, "low": 24806, "close": 24821, "volume": 0})
    assert round(bar["move"], 2) == -0.47
    assert round(pulse.move(bar["open"], 24850), 2) == 0.35
    assert round(pulse.move(bar["close"], 24850), 2) == -0.12
    assert pulse.opening_bar({**bar, "low": 24940}) is None
    scan = pulse.breadth({"A", "B", "C", "D", "MISSING"}, {
        "A": {"daily": 2}, "B": {"daily": -2}, "C": {"daily": 0}, "D": {"daily": None},
    })
    assert scan == {"up":1, "down":1, "flat":1, "total":5, "covered":3}


def test_day_key_deduplicates_photo_and_notice(monkeypatch):
    opened = datetime(2026, 11, 16, 9, 15, tzinfo=pulse.INDIA_TIME)
    monkeypatch.setattr(pulse, "session_at", lambda _: SimpleNamespace(opens_at=opened))
    monkeypatch.setattr(pulse, "get_or_create_market_pulse_policy", lambda _: SimpleNamespace(enabled=True))
    monkeypatch.setattr(pulse, "_eligible_recipients", lambda *_: [SimpleNamespace(recipient_id="r")])
    monkeypatch.setattr(pulse, "build_opening_pulse", lambda *args: None)
    deliver = Mock(return_value={"sent":1, "failed":0, "skipped":0})
    monkeypatch.setattr(pulse, "_deliver_event", deliver)
    store = {}
    monkeypatch.setattr(pulse, "load_state", lambda _, key: store.get(key, {}))
    monkeypatch.setattr(pulse, "save_state", lambda _, key, value: store.update({key:value}))
    db = Mock()
    db.execute.return_value.scalars.side_effect = [[], [], ["r"]]
    assert pulse.dispatch(db, "token", opened+timedelta(minutes=16))["status"] == "WAITING_FOR_VERIFIED_CANDLE"
    assert pulse.dispatch(db, "token", opened+timedelta(minutes=18))["status"] == "INCOMPLETE_NOTICE"
    assert deliver.call_args.kwargs["event_key"] == "opening-pulse:2026-11-16"
    assert pulse.dispatch(db, "token", opened+timedelta(minutes=19))["status"] == "ALREADY_DELIVERED"
    assert deliver.call_count == 1
