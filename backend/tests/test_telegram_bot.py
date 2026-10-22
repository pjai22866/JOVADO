import httpx
import pytest

from app.services import telegram_bot
from app.services.telegram_alerts import ResearchAlert, compose_research_alert
from app.services.telegram_bot import TelegramBotClient, TelegramBotError


class FakeClient:
    def __init__(self, responses, calls):
        self.responses = responses if hasattr(responses, "__next__") else iter(responses)
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def post(self, url, json=None):
        self.calls.append((url, json))
        return next(self.responses)


def test_telegram_client_uses_named_bot_api_endpoints(monkeypatch):
    calls = []
    responses = [
        httpx.Response(200, json={"ok": True, "result": {"id": 1, "first_name": "JOVADO"}}),
        httpx.Response(200, json={"ok": True, "result": {"message_id": 71}}),
    ]
    response_iter = iter(responses)
    monkeypatch.setattr(telegram_bot.httpx, "Client", lambda **_kwargs: FakeClient(response_iter, calls))

    client = TelegramBotClient("123456:fixture-token-not-real")
    assert client.get_me()["first_name"] == "JOVADO"
    assert client.send_message("987654", "Test") == "71"
    assert calls[0][0].endswith("/getMe")
    assert calls[1][0].endswith("/sendMessage")
    assert calls[1][1]["chat_id"] == "987654"


def test_discover_chats_deduplicates_started_personal_chats(monkeypatch):
    calls = []
    updates = [
        {"message": {"chat": {"id": 10, "type": "private", "first_name": "Jaimin"}}},
        {"edited_message": {"chat": {"id": 10, "type": "private", "first_name": "Jaimin"}}},
        {"message": {"chat": {"id": -20, "type": "supergroup", "title": "Family"}}},
        {"my_chat_member": {"chat": {"id": -21, "type": "group", "title": "JOVADO Family Alerts"}}},
    ]
    response = httpx.Response(200, json={"ok": True, "result": updates})
    monkeypatch.setattr(telegram_bot.httpx, "Client", lambda **_kwargs: FakeClient([response], calls))

    chats = TelegramBotClient("123456:fixture-token-not-real").discover_chats()
    assert chats == [
        {"chat_id": "-20", "label": "Family", "recipient_type": "GROUP"},
        {"chat_id": "-21", "label": "JOVADO Family Alerts", "recipient_type": "GROUP"},
        {"chat_id": "10", "label": "Jaimin", "recipient_type": "PERSONAL"},
    ]


def test_command_updates_and_inline_choices_use_the_expected_payload(monkeypatch):
    calls = []
    response_iter = iter([
        httpx.Response(200, json={"ok": True, "result": [{"update_id": 41, "message": {"text": "/gcd RELIANCE"}}]}),
        httpx.Response(200, json={"ok": True, "result": {"message_id": 72}}),
    ])
    monkeypatch.setattr(telegram_bot.httpx, "Client", lambda **_kwargs: FakeClient(response_iter, calls))

    client = TelegramBotClient("123456:fixture-token-not-real")
    assert client.get_updates(offset=40)[0]["update_id"] == 41
    assert client.send_message("987654", "Choose a symbol", reply_markup={"inline_keyboard": [[{"text": "Quick RELIANCE", "callback_data": "gcd:q:RELIANCE"}]]}) == "72"
    assert calls[0][0].endswith("/getUpdates")
    assert calls[0][1]["offset"] == 40
    assert calls[0][1]["allowed_updates"] == ["message", "callback_query"]
    assert calls[1][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "gcd:q:RELIANCE"


def test_telegram_client_can_register_the_truthful_slash_command_menu(monkeypatch):
    calls = []
    responses = [httpx.Response(200, json={"ok": True, "result": True}) for _ in range(3)]
    monkeypatch.setattr(telegram_bot.httpx, "Client", lambda **_kwargs: FakeClient(responses, calls))

    TelegramBotClient("123456:fixture-token-not-real").set_commands([
        {"command": "gcd", "description": "Check a stock's GCD cycle"},
        {"command": "seasonality", "description": "Check a stock's monthly history"},
        {"command": "menu", "description": "Show available research modes"},
        {"command": "help", "description": "Show available commands"},
    ])
    assert all(url.endswith("/setMyCommands") for url, _payload in calls)
    assert [item["command"] for item in calls[0][1]["commands"]] == ["gcd", "seasonality", "menu", "help"]
    assert [payload.get("scope") for _url, payload in calls] == [
        None,
        {"type": "all_private_chats"},
        {"type": "all_group_chats"},
    ]
    group_commands = calls[-1][1]["commands"]
    assert next(command for command in group_commands if command["command"] == "gcd").get("is_ephemeral") is None
    assert next(command for command in group_commands if command["command"] == "seasonality").get("is_ephemeral") is True
    assert next(command for command in group_commands if command["command"] == "menu").get("is_ephemeral") is None


def test_telegram_client_sends_and_edits_a_member_only_group_message(monkeypatch):
    calls = []
    responses = iter([
        httpx.Response(200, json={"ok": True, "result": {"ephemeral_message_id": 73}}),
        httpx.Response(200, json={"ok": True, "result": True}),
    ])
    monkeypatch.setattr(telegram_bot.httpx, "Client", lambda **_kwargs: FakeClient(responses, calls))

    client = TelegramBotClient("123456:fixture-token-not-real")
    assert client.send_ephemeral_message("-1001", 55, "Private seasonal research") == 73
    client.edit_ephemeral_message("-1001", 55, 73, "Updated private research")

    assert calls[0][0].endswith("/sendMessage")
    assert calls[0][1]["ephemeral_message_parameters"] == {"receiver_user_id": 55}
    assert calls[1][0].endswith("/editEphemeralMessageText")
    assert calls[1][1]["ephemeral_message_id"] == 73


def test_telegram_client_uses_provider_error_without_exposing_token(monkeypatch):
    calls = []
    response = httpx.Response(401, json={"ok": False, "description": "Unauthorized"})
    monkeypatch.setattr(telegram_bot.httpx, "Client", lambda **_kwargs: FakeClient([response], calls))

    with pytest.raises(TelegramBotError, match="Unauthorized") as error:
        TelegramBotClient("123456:fixture-token-not-real").get_me()
    assert "fixture-token-not-real" not in str(error.value)


def test_research_alert_message_has_research_context_but_no_private_trade_fields():
    message = compose_research_alert(
        ResearchAlert(
            symbol="TEXINFRA",
            status="Ready for review",
            sources="GCD Cycle + CSS",
            reason="Cycle and technical evidence are aligned.",
            review_zone="₹96–₹100",
            invalidation="Review below ₹92",
            as_of="2026-10-13",
        )
    )
    assert "TEXINFRA — Ready for review" in message
    assert "Source: GCD Cycle + CSS" in message
    assert "Review zone: ₹96–₹100" in message
    assert "Research alert only" in message
    assert "quantity" not in message.lower()
    assert "p&l" not in message.lower()


def test_telegram_rate_limit_retries_once_using_provider_delay(monkeypatch):
    calls = []
    responses = iter([
        httpx.Response(429, json={'ok': False, 'parameters': {'retry_after': 1}}),
        httpx.Response(200, json={'ok': True, 'result': {'message_id': 80}}),
    ])
    monkeypatch.setattr(telegram_bot.httpx, 'Client', lambda **kwargs: FakeClient(responses, calls))
    slept = []
    monkeypatch.setattr(telegram_bot.time, 'sleep', slept.append)
    assert TelegramBotClient('test:fixture').send_message('12345', 'Dated research') == '80'
    assert len(calls) == 2
    assert slept == [1.1]
