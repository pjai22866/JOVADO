from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from app.services import telegram_alerts as alerts


def _prepare(monkeypatch, freshness):
    from app.services import telegram_research_workflow as workflow
    monkeypatch.setattr(workflow, 'index_overview', lambda db, day: 'Index overview')
    monkeypatch.setattr(workflow, 'daily_flow_sections', lambda day, **kwargs: ['Flow watch'])
    monkeypatch.setattr(workflow, 'market_stock_rows', lambda db, report, day: {'rows': []})
    monkeypatch.setattr(alerts, "get_or_create_market_pulse_policy", lambda db: SimpleNamespace(enabled=True))
    monkeypatch.setattr(alerts, "market_source_freshness", lambda now: freshness)
    delivery = Mock(return_value={"sent": 1, "skipped": 0, "failed": 0})
    monkeypatch.setattr(alerts, "_deliver_event", delivery)
    return delivery


def test_morning_uses_previous_completed_close_and_morning_event_date(monkeypatch):
    delivery = _prepare(monkeypatch, {"fresh": True, "latest_price_date": "2026-10-21"})
    monkeypatch.setattr(alerts, "latest_market_report", lambda kind: {
        "status": "COMPLETED", "market_date": "2026-10-21",
        "primary_leaders": [], "primary_laggards": [],
    })
    monkeypatch.setattr(alerts, "get_sector_stock_action_desk", lambda days: {"rows": []})
    result = alerts.dispatch_morning_market_pulse(None, "test", now=datetime(2026, 10, 22, 8, 45, tzinfo=ZoneInfo("Asia/Kolkata")))
    assert result["status"] == "READY"
    assert delivery.call_count == 2
    assert delivery.call_args_list[0].kwargs["event_key"] == "market-pulse-morning:2026-10-22:1"
    assert "Data verified: 21-10-26 close" in delivery.call_args_list[0].kwargs["message"]


def test_stale_data_sends_status_without_building_stock_queue(monkeypatch):
    delivery = _prepare(monkeypatch, {"fresh": False, "latest_price_date": "2026-10-19", "expected_market_date": "2026-10-21"})
    monkeypatch.setattr(alerts, "get_sector_stock_action_desk", lambda days: (_ for _ in ()).throw(AssertionError("must not build stale queue")))
    result = alerts.dispatch_morning_market_pulse(None, "test", now=datetime(2026, 10, 22, 8, 45, tzinfo=ZoneInfo("Asia/Kolkata")))
    assert result["status"] == "STALE_STATUS_SENT"
    assert delivery.call_count == 1
    assert "No change in confirmed market data" in delivery.call_args.kwargs["message"]


def test_missing_derived_report_still_sends_morning_status(monkeypatch):
    delivery = _prepare(monkeypatch, {"fresh": True, "latest_price_date": "2026-10-21"})
    monkeypatch.setattr(alerts, "latest_market_report", lambda kind: None)
    result = alerts.dispatch_morning_market_pulse(None, "test", now=datetime(2026, 10, 22, 8, 45, tzinfo=ZoneInfo("Asia/Kolkata")))
    assert result["status"] == "STALE_STATUS_SENT"
    assert delivery.call_count == 1


def test_exchange_holiday_skips_all_delivery(monkeypatch):
    delivery = _prepare(monkeypatch, {})
    result = alerts.dispatch_morning_market_pulse(None, "test", now=datetime(2026, 10, 20, 8, 45, tzinfo=ZoneInfo("Asia/Kolkata")))
    assert result["status"] == "SKIPPED"
    delivery.assert_not_called()
