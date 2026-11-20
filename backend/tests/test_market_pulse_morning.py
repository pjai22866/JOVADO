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
    from app.services import morning_brief_data, morning_brief_intraday_preview, planning_report_images
    builder = Mock(return_value={"as_of": "2026-10-21"})
    monkeypatch.setattr(morning_brief_data, "build_morning_brief", builder)
    projector = Mock(side_effect=lambda db, data, now: {**data, "view_mode": "PLANNING", "_approved_planning": True})
    renderer = Mock(return_value=b"photo")
    monkeypatch.setattr(morning_brief_intraday_preview, "project_preview_data", projector)
    monkeypatch.setattr(planning_report_images, "render_planning_morning", renderer)
    result = alerts.dispatch_morning_market_pulse(None, "test", now=datetime(2026, 10, 22, 8, 45, tzinfo=ZoneInfo("Asia/Kolkata")))
    assert result["status"] == "READY"
    assert result["format"] == "photo"
    assert delivery.call_count == 1
    assert delivery.call_args.kwargs["event_key"] == "market-pulse-morning:2026-10-22:brief"
    assert "NSE data: 21-10-2026 close" in delivery.call_args.kwargs["message"]
    assert delivery.call_args.kwargs["photo"] == b"photo"
    assert str(builder.call_args.args[1]) == "2026-10-21"
    assert projector.call_count == 1
    assert renderer.call_args.args[0]["view_mode"] == "PLANNING"
    assert renderer.call_args.args[0]["_approved_planning"] is True
    assert "1D / 5D / 10D / 15D / 20D" in delivery.call_args.kwargs["message"]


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


def test_photo_uses_multipart_and_returns_provider_message_id(monkeypatch):
    import httpx
    from app.services import telegram_bot

    def respond(request):
        assert request.url.path.endswith("/sendPhoto")
        assert request.headers["content-type"].startswith("multipart/form-data")
        body = request.read()
        assert b'name="chat_id"' in body and b'12345' in body
        assert b'filename="tradon-report.png"' in body
        assert b'image/png' in body and b'example PNG bytes' in body
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 73}})

    client = httpx.Client(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(telegram_bot.httpx, "Client", lambda **kwargs: client)
    assert telegram_bot.TelegramBotClient("test").send_photo("12345", b"example PNG bytes", "Morning brief") == "73"


def test_52_week_file_validates_effective_and_hit_dates():
    from datetime import date
    from app.services.morning_brief_data import parse_52_week_report

    effective, completed = date(2026, 11, 16), date(2026, 11, 13)
    content = """NSE adjusted report
Effective for 16-Nov-2026
SYMBOL,SERIES,52_Week_High_Date,52_Week_Low_DT
A,EQ,13-NOV-2026,10-NOV-2026
A,BE,13-NOV-2026,10-NOV-2026
B,EQ,12-NOV-2026,13-NOV-2026
ETF,EQ,13-NOV-2026,13-NOV-2026
"""
    assert parse_52_week_report(content, effective, completed, {"A", "B"}) == {
        "covered": 2, "highs": ["A"], "lows": ["B"],
    }


def test_brief_delivery_requires_bullish_same_session_history(monkeypatch):
    from datetime import date, timedelta
    from app.services import morning_brief_data as brief

    day = date(2026, 11, 13)
    dates = [day - timedelta(days=n) for n in reversed(range(brief.RSI_HISTORY_SESSIONS))]
    monkeypatch.setattr(brief, "reference_dates", lambda *_: dates[:-1])
    histories = []
    for i, session in enumerate(dates):
        histories.extend([("RISING", session, 100 + i, dates[0]),
                          ("FALLING", session, 500 - i, dates[0])])
        if session != day:
            histories.append(("STALE", session, 100 + i, dates[0]))
    db = Mock()
    db.execute.return_value = histories
    delivery = [{"symbol": symbol, "delivery_quantity_ratio": quantity, "volume_shock": volume}
                for symbol, quantity, volume in (("RISING", 1.5, 1.2), ("FALLING", 2, 2),
                                                  ("STALE", 2, 2), ("LOWVOL", 2, 1.19))]

    matches, unverified = brief._bullish_delivery_rows(db, delivery, day)
    assert matches == [{**delivery[0], "rsi": 100}]
    assert unverified == 1
    assert db.execute.call_args.args[1] == {
        "symbols": ["RISING", "FALLING", "STALE"], "dates": dates,
    }
