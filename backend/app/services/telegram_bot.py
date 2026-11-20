"""A small, explicit Telegram Bot API client.

No scanner or trading engine imports this module.  Notification delivery is
deliberately opt-in from a dedicated notification workflow so a market scan
can never unexpectedly send a message or place an order.
"""
from __future__ import annotations

from typing import Any
import time

import httpx


class TelegramBotError(RuntimeError):
    pass


class TelegramDeliveryUncertain(TelegramBotError):
    """The provider may already have processed the request."""


class TelegramBotClient:
    def __init__(self, token: str):
        if not token.strip():
            raise TelegramBotError("Telegram bot token is not configured.")
        self._base_url = f"https://api.telegram.org/bot{token.strip()}"

    def _request(self, endpoint: str, payload: dict[str, Any] | None = None, *, timeout_seconds: float = 12.0, files: dict[str, tuple[str, bytes, str]] | None = None, _rate_limit_retry: bool = True) -> Any:
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                url = f"{self._base_url}/{endpoint}"
                response = client.post(url, data=payload, files=files) if files else client.post(url, json=payload)
        except httpx.HTTPError as exc:
            error = TelegramBotError if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)) else TelegramDeliveryUncertain
            raise error("Telegram could not be reached. Check your internet connection and try again.") from exc

        try:
            body = response.json()
        except ValueError as exc:
            raise TelegramDeliveryUncertain("Telegram returned an unreadable response.") from exc
        if not isinstance(body, dict) or response.status_code >= 500:
            raise TelegramDeliveryUncertain("Telegram did not confirm the request outcome.")
        if response.status_code == 429 and _rate_limit_retry:
            delay = (body.get('parameters') or {}).get('retry_after')
            if isinstance(delay, (int, float)) and 0 <= delay <= 60:
                time.sleep(delay + 0.1)
                return self._request(endpoint, payload, timeout_seconds=timeout_seconds, files=files, _rate_limit_retry=False)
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

    def get_updates(self, *, offset: int | None = None, timeout_seconds: int = 0) -> list[dict[str, Any]]:
        """Read updates, optionally using Telegram's efficient long poll."""
        wait = max(0, min(int(timeout_seconds), 50))
        payload: dict[str, Any] = {"timeout": wait, "allowed_updates": ["message", "callback_query"]}
        if offset is not None:
            payload["offset"] = offset
        # Telegram long-polling may hold the connection for the full wait
        # period.  Keep a generous transport margin so a healthy quiet poll
        # does not look like an error in the listener log.
        result = self._request("getUpdates", payload, timeout_seconds=max(30.0, wait + 25.0))
        return [item for item in result if isinstance(item, dict)] if isinstance(result, list) else []

    def answer_callback_query(self, callback_query_id: str, *, text: str | None = None, show_alert: bool = False) -> None:
        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text[:200]
            payload["show_alert"] = show_alert
        self._request("answerCallbackQuery", payload)

    def send_chat_action(self, chat_id: str, action: str = "typing") -> None:
        """Show a short native Telegram progress indicator while researching."""
        self._request("sendChatAction", {"chat_id": chat_id, "action": action})

    def set_commands(self, commands: list[dict[str, Any]]) -> None:
        """Register the slash menu in private chats and configured groups.

        Telegram can retain a chat-type-specific command scope from an older
        setup.  Updating all three scopes makes the same truthful menu appear
        when a member types ``/`` in their personal chat or the family group.
        """
        scopes: tuple[dict[str, str] | None, ...] = (
            None,
            {"type": "all_private_chats"},
            {"type": "all_group_chats"},
        )
        for scope in scopes:
            scoped_commands = [dict(command) for command in commands]
            if scope == {"type": "all_group_chats"}:
                # Family-group Seasonality is deliberately a private command:
                # both the typed command and JOVADO's answer are visible only
                # to the member who requested it. GCD retains its established
                # public-command/private-result flow.
                for command in scoped_commands:
                    if command.get("command") in {"seasonality", "market", "flow", "research"}:
                        command["is_ephemeral"] = True
            payload: dict[str, Any] = {"commands": scoped_commands}
            if scope is not None:
                payload["scope"] = scope
            self._request("setMyCommands", payload)

    def send_message(self, chat_id: str, text: str, *, reply_markup: dict[str, Any] | None = None) -> str | None:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        result = self._request("sendMessage", payload)
        return str(result.get("message_id")) if isinstance(result, dict) and result.get("message_id") is not None else None

    def send_photo(self, chat_id: str, photo: bytes, caption: str) -> str | None:
        result = self._request(
            "sendPhoto", {"chat_id": chat_id, "caption": caption},
            files={"photo": ("tradon-report.png", photo, "image/png")}, timeout_seconds=30,
        )
        return str(result["message_id"]) if isinstance(result, dict) and result.get("message_id") is not None else None

    def send_document(self, chat_id: str, document: bytes, filename: str, caption: str) -> str:
        """Upload the original PDF as a file, retaining all three pages."""
        if not document.startswith(b"%PDF-") or not filename.lower().endswith(".pdf"):
            raise ValueError("A PDF document is required")
        result = self._request(
            "sendDocument", {"chat_id": chat_id, "caption": caption},
            files={"document": (filename, document, "application/pdf")}, timeout_seconds=60,
        )
        if not isinstance(result, dict) or result.get("message_id") is None:
            raise TelegramDeliveryUncertain("Telegram did not acknowledge the PDF upload")
        return str(result["message_id"])

    def send_photo_album(self, chat_id: str, photos: tuple[bytes, ...], caption: str) -> str | None:
        if not 2 <= len(photos) <= 10:
            raise ValueError("A Telegram photo album must contain 2–10 images")
        from json import dumps

        media = [{"type":"photo", "media":f"attach://page{i}"} for i in range(1,len(photos)+1)]
        media[0]["caption"] = caption
        files = {f"page{i}": (f"tradon-hourly-{i}.png", photo, "image/png")
                 for i, photo in enumerate(photos, 1)}
        result = self._request("sendMediaGroup", {"chat_id":chat_id,"media":dumps(media)},
                               files=files, timeout_seconds=45)
        if not isinstance(result,list) or len(result) != len(photos) or not all(
            isinstance(row,dict) and row.get("message_id") is not None for row in result
        ):
            raise TelegramBotError("Telegram did not acknowledge all album pages")
        return str(result[0]["message_id"])

    def send_ephemeral_message(
        self,
        chat_id: str,
        receiver_user_id: str | int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        callback_query_id: str | None = None,
    ) -> int | None:
        """Send a group response visible only to its requesting member."""
        ephemeral_parameters: dict[str, Any] = {"receiver_user_id": int(receiver_user_id)}
        if callback_query_id:
            ephemeral_parameters["callback_query_id"] = callback_query_id
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": True,
            "ephemeral_message_parameters": ephemeral_parameters,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        result = self._request("sendMessage", payload)
        value = result.get("ephemeral_message_id") if isinstance(result, dict) else None
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def edit_message(self, chat_id: str, message_id: int, text: str, *, reply_markup: dict[str, Any] | None = None) -> None:
        """Replace an inline filter view instead of filling Telegram with menus."""
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "disable_web_page_preview": True,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        self._request("editMessageText", payload)

    def edit_ephemeral_message(
        self,
        chat_id: str,
        receiver_user_id: str | int,
        ephemeral_message_id: int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Edit a member-only message inside a group conversation."""
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "receiver_user_id": int(receiver_user_id),
            "ephemeral_message_id": int(ephemeral_message_id),
            "text": text,
            "disable_web_page_preview": True,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        self._request("editEphemeralMessageText", payload)
