import httpx
import pytest

from app.services import telegram_bot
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


def test_telegram_client_uses_provider_error_without_exposing_token(monkeypatch):
    calls = []
    response = httpx.Response(401, json={"ok": False, "description": "Unauthorized"})
    monkeypatch.setattr(telegram_bot.httpx, "Client", lambda **_kwargs: FakeClient([response], calls))

    with pytest.raises(TelegramBotError, match="Unauthorized") as error:
        TelegramBotClient("123456:fixture-token-not-real").get_me()
    assert "fixture-token-not-real" not in str(error.value)
