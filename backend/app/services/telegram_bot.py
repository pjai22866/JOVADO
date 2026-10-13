"""A small, explicit Telegram Bot API client.

No scanner or trading engine imports this module.  Notification delivery is
deliberately opt-in from a dedicated notification workflow so a market scan
can never unexpectedly send a message or place an order.
"""
from __future__ import annotations

from typing import Any

import httpx


class TelegramBotError(RuntimeError):
    pass


class TelegramBotClient:
    def __init__(self, token: str):
        if not token.strip():
            raise TelegramBotError("Telegram bot token is not configured.")
        self._base_url = f"https://api.telegram.org/bot{token.strip()}"

    def _request(self, endpoint: str, payload: dict[str, Any] | None = None) -> Any:
        try:
            with httpx.Client(timeout=12.0) as client:
                response = client.post(f"{self._base_url}/{endpoint}", json=payload)
        except httpx.HTTPError as exc:
            raise TelegramBotError("Telegram could not be reached. Check your internet connection and try again.") from exc

        try:
            body = response.json()
        except ValueError as exc:
            raise TelegramBotError("Telegram returned an unreadable response.") from exc
        if not response.is_success or not body.get("ok"):
            raise TelegramBotError(str(body.get("description") or "Telegram rejected the request."))
        return body.get("result")

    def get_me(self) -> dict[str, Any]:
        result = self._request("getMe")
        return result if isinstance(result, dict) else {}

    def discover_chats(self) -> list[dict[str, str]]:
        result = self._request(
            "getUpdates",
            {"timeout": 0, "allowed_updates": ["message", "edited_message", "channel_post", "my_chat_member"]},
        )
        chats: dict[str, dict[str, str]] = {}
        for update in result if isinstance(result, list) else []:
            message = None
            membership = None
            if isinstance(update, dict):
                message = update.get("message") or update.get("edited_message") or update.get("channel_post")
                membership = update.get("my_chat_member")
            chat = message.get("chat") if isinstance(message, dict) else None
            if not isinstance(chat, dict) and isinstance(membership, dict):
                chat = membership.get("chat")
            if not isinstance(chat, dict) or chat.get("id") is None:
                continue
            chat_id = str(chat["id"])
            title = str(chat.get("title") or " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")])) or chat.get("username") or chat_id)
            chat_type = "GROUP" if str(chat.get("type", "private")) in {"group", "supergroup", "channel"} else "PERSONAL"
            chats[chat_id] = {"chat_id": chat_id, "label": title, "recipient_type": chat_type}
        return sorted(chats.values(), key=lambda item: (item["recipient_type"], item["label"].lower()))

    def send_message(self, chat_id: str, text: str) -> str | None:
        result = self._request("sendMessage", {"chat_id": chat_id, "text": text, "disable_web_page_preview": True})
        return str(result.get("message_id")) if isinstance(result, dict) and result.get("message_id") is not None else None
