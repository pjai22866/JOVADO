from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
from fastapi.testclient import TestClient

from app import main
from app.api import scan_workspace
from app.engines.research import fo_data
from app.services import live_market_collector, live_market_history, scanner_formula_runner


def test_front_contract_retains_its_missing_oi(monkeypatch):
    rows = pd.DataFrame([
        {"date": date(2026, 11, 18), "expiry": date(2026, 11, 24), "oi": None, "close": 100},
        {"date": date(2026, 11, 18), "expiry": date(2026, 12, 29), "oi": 500, "close": 105},
    ])
    monkeypatch.setattr(fo_data.engine, "connect", MagicMock())
    monkeypatch.setattr(fo_data.pd, "read_sql", lambda *args, **kwargs: rows)
    front = fo_data.get_futures_oi_series("TEST").iloc[0]
    assert front["close"] == 100
    assert pd.isna(front["oi"])
    monkeypatch.setattr(fo_data, "get_current_expiries_oi", lambda *args, **kwargs: rows)
    assert fo_data.get_rollover("TEST") == {"available": False}


def test_short_addition_fees_reduce_realised_pnl(monkeypatch):
    monkeypatch.setattr(scan_workspace, "_portfolio_session", lambda *args: None)
    db = MagicMock()
    db.scalar.return_value = SimpleNamespace(
        position_id="position", direction="SHORT", entry_price=100, quantity=10, status="OPEN",
    )
    request = MagicMock()
    day = date(2026, 11, 18)
    addition = scan_workspace.PositionAdditionRequest(added_on=day, quantity=10, entry_price=100, charges=20)
    scan_workspace.record_position_addition("portfolio", "position", addition, request, db)
    exit_request = scan_workspace.PositionExitRequest(exited_on=day, quantity=20, exit_price=100, charges=0)
    result = scan_workspace.record_partial_exit("portfolio", "position", exit_request, request, db)
    assert result["realised_pnl"] == -20


def test_resampler_stops_at_incomplete_bucket():
    opens = datetime(2026, 11, 18, 3, 45, tzinfo=timezone.utc)

    def bar(offset):
        return SimpleNamespace(ts=opens + timedelta(minutes=offset), open=100, high=101, low=99, close=100, volume=10)

    rows = [bar(offset) for offset in range(15) if offset != 6]
    result = scanner_formula_runner._resample_intraday(rows, "5min", opens, opens + timedelta(minutes=15))
    assert len(result) == 1
    assert result.iloc[0]["volume"] == 50
    assert scanner_formula_runner._resample_intraday(rows[:1], "5min", opens, opens + timedelta(minutes=15)) is None


def test_flush_keeps_candle_replaced_during_write(monkeypatch):
    stamp = datetime(2026, 11, 18, 4, tzinfo=timezone.utc)
    key = ("TEST", stamp)
    older = {"symbol": "TEST", "ts": stamp, "close": 100}
    newer = {**older, "close": 101}
    bars = {key: older}
    monkeypatch.setattr(live_market_collector, "_bars", bars)

    def save(rows):
        assert rows == [older]
        bars[key] = newer

    monkeypatch.setattr(live_market_history, "save_bars", save)
    live_market_collector.flush_bars()
    assert bars[key] is newer


def test_unavailable_database_fails_readiness(monkeypatch):
    monkeypatch.setattr(main.engine, "connect", MagicMock(side_effect=OSError("offline")))
    response = TestClient(main.app).get("/health")
    assert response.status_code == 503
    assert response.json()["db_ok"] is False


def test_desktop_bridge_rejects_direct_and_cross_site_writes(monkeypatch):
    monkeypatch.setattr(main, "bridge_token", "local-test-bridge")
    client = TestClient(main.app)
    path = "/api/notifications/telegram/recipients"
    assert client.post(path).status_code == 403
    headers = {"x-tradon-api-bridge": "local-test-bridge"}
    assert client.post(path, headers={**headers, "sec-fetch-site": "cross-site"}).status_code == 403
    # The authorized request reaches request-body validation without a database write.
    assert client.post(path, headers=headers).status_code == 422


def test_formula_runner_counts_missing_target_candle_without_running_formula(monkeypatch):
    target = date(2026, 11, 18)
    db = MagicMock()
    db.scalar.side_effect = [target, None]
    db.scalars.return_value.all.return_value = []
    session = MagicMock()
    session.__enter__.return_value = db
    monkeypatch.setattr(scanner_formula_runner, "SessionLocal", lambda: session)
    monkeypatch.setattr(scanner_formula_runner, "latest_completed_market_date", lambda: (target, None))
    monkeypatch.setattr(scanner_formula_runner, "get_etf_excluded_symbols", set)
    monkeypatch.setattr(scanner_formula_runner, "_daily_groups", lambda *args, **kwargs: [
        ("TEST", [SimpleNamespace(date=target - timedelta(days=1))]),
    ])
    evaluate = MagicMock()
    monkeypatch.setattr(scanner_formula_runner, "evaluate_external_scanners", evaluate)
    report = scanner_formula_runner.run_user_formula_scanners(
        scanner_ids=("custom_01_daily_momentum_burst",),
    )
    evaluate.assert_not_called()
    assert report["status"] == "DATA_REQUIRED"
    assert report["runs"][0]["matches"] == 0
    assert report["runs"][0]["result_counts"] == {"DATA_REQUIRED": 1}


def test_oauth_callback_rejects_missing_or_mismatched_state(monkeypatch):
    from app.api.data import upstox_auth
    from app.upstox_callback_server import app

    exchange = MagicMock()
    monkeypatch.setattr(upstox_auth.upstox_auth, "exchange_code_for_token", exchange)
    client = TestClient(app)
    client.cookies.set("tradon_upstox_state", "expected")
    for params in ({"code": "mock"}, {"code": "mock", "state": "different"}):
        assert client.get("/api/upstox/callback", params=params).status_code == 400
    exchange.assert_not_called()


def test_uncertain_delivery_is_claimed_before_send_and_not_retried(monkeypatch):
    from app.services import telegram_alerts
    from app.services.telegram_bot import TelegramDeliveryUncertain

    recipient = SimpleNamespace(recipient_id="chosen", chat_id="chat")
    monkeypatch.setattr(telegram_alerts, "_eligible_recipients", lambda *args: [recipient])
    delivery = SimpleNamespace(status="SENDING", error_message=None)
    db = MagicMock()
    db.scalar.side_effect = ["claim", None]
    db.get.return_value = delivery
    client = MagicMock()

    def send(*args):
        db.commit.assert_called_once()
        raise TelegramDeliveryUncertain("Provider outcome unknown")

    client.send_message.side_effect = send
    monkeypatch.setattr(telegram_alerts, "TelegramBotClient", lambda token: client)
    args = {"event_key": "test-key", "category": "TEST", "message": "test"}
    assert telegram_alerts._deliver_event(db, "fake", None, **args)["failed"] == 1
    assert delivery.status == "UNKNOWN"
    assert telegram_alerts._deliver_event(db, "fake", None, **args)["skipped"] == 1
    client.send_message.assert_called_once_with("chat", "test")


def test_oauth_login_and_callback_share_state_on_registered_host(monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    from app.api.data import upstox_auth
    from app.upstox_callback_server import app

    monkeypatch.setattr(upstox_auth.upstox_auth.settings, "upstox_redirect_uri",
                        "http://localhost:8020/api/upstox/callback")
    exchange = MagicMock(return_value={"access_token": "fake"})
    monkeypatch.setattr(upstox_auth.upstox_auth, "exchange_code_for_token", exchange)
    monkeypatch.setattr(upstox_auth.upstox_auth, "save_token", lambda *args: SimpleNamespace(
        user_name="<sample>", email=None, broker="Upstox", expires_at=datetime(2026, 11, 19, tzinfo=timezone.utc),
    ))
    proxied = TestClient(app, base_url="http://127.0.0.1:8021")
    redirect = proxied.get("/api/upstox/login", follow_redirects=False)
    assert redirect.headers["location"] == "http://localhost:8020/api/upstox/login"

    client = TestClient(app, base_url="http://localhost:8020")
    login = client.get("/api/upstox/login", follow_redirects=False)
    state = parse_qs(urlsplit(login.headers["location"]).query)["state"][0]
    assert state == client.cookies["tradon_upstox_state"]
    assert "HttpOnly" in login.headers["set-cookie"]
    callback = client.get("/api/upstox/callback", params={"code": "mock", "state": state})
    assert callback.status_code == 200
    assert "&lt;sample&gt;" in callback.text
    assert "tradon_upstox_state" not in client.cookies
    exchange.assert_called_once_with("mock")
