"""Safe, local Telegram replies for on-demand GCD research.

The worker only reads commands from enabled JOVADO recipients.  It uses the
already-completed GCD Radar batch, so a Telegram message can never trigger a
market download, a live calculation, an order, or a portfolio disclosure.
"""
from __future__ import annotations

from datetime import datetime, timezone
from difflib import get_close_matches
import logging
import re
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.prices import Price
from app.db.models.telegram import TelegramBotCursor, TelegramDelivery, TelegramRecipient
from app.engines.research.gcd_cycle_radar import get_gcd_cycle_radar
from app.services.telegram_bot import TelegramBotClient, TelegramBotError


CURSOR_KEY = "GCD_COMMANDS"
_COMMAND = re.compile(r"^/?gcd(?:@\w+)?(?:\s+([A-Za-z0-9&._-]+))?(?:\s+(full))?\s*$", re.IGNORECASE)
_HELP_COMMAND = re.compile(r"^/?(?:help|start)(?:@\w+)?\s*$", re.IGNORECASE)
logger = logging.getLogger(__name__)

# This is intentionally a real menu, not a list of future promises.  New
# commands join only once their backend logic and privacy rules exist.
TELEGRAM_COMMANDS = [
    {"command": "gcd", "description": "Check a stock's GCD cycle"},
    {"command": "help", "description": "Show available JOVADO research commands"},
]


def _readable(value: object | None) -> str:
    return str(value or "Unavailable").replace("_", " ").title()


def _price(value: object | None) -> str:
    try:
        return f"₹{float(value):,.2f}"
    except (TypeError, ValueError):
        return "Unavailable"


def _pre_cycle_delivery_text(pre_cycle: dict) -> str:
    """Give a useful reason instead of a bare, misleading 'Unavailable'."""
    if not pre_cycle:
        return "Pending next completed GCD Radar refresh"
    signal = _readable(pre_cycle.get("signal"))
    reason = str(pre_cycle.get("reason") or "").strip()
    return f"{signal} — {reason}" if reason and signal in {"Unavailable", "Wait"} else signal


def _current_delivery_text(delivery: dict) -> str:
    trend = _readable(delivery.get("trend"))
    if delivery.get("avg_5d_pct") is None and delivery.get("avg_20d_pct") is None:
        return f"{trend} — {delivery.get('reason') or 'No delivery percentage is stored.'}"
    return f"{trend} · 5D {delivery.get('avg_5d_pct') if delivery.get('avg_5d_pct') is not None else '—'}% / 20D {delivery.get('avg_20d_pct') if delivery.get('avg_20d_pct') is not None else '—'}%"


def _normalise_symbol(value: str) -> str:
    symbol = value.strip().upper()
    return symbol[:-3] if symbol.endswith(".NS") else symbol


def suggest_symbols(query: str, symbols: list[str]) -> list[str]:
    """Offer explicit choices, never a guessed stock result."""
    clean = _normalise_symbol(query)
    if not clean:
        return []
    prefix = [symbol for symbol in symbols if symbol.startswith(clean)]
    contains = [symbol for symbol in symbols if clean in symbol and symbol not in prefix]
    close = get_close_matches(clean, symbols, n=5, cutoff=0.62)
    return (prefix + contains + [symbol for symbol in close if symbol not in prefix and symbol not in contains])[:3]


def _help_message() -> str:
    return "\n".join([
        "JOVADO • GCD research",
        "",
        "Use /gcd SYMBOL for a quick GCD check.",
        "Use /gcd SYMBOL full for the detailed research view.",
        "Type / to open the available command menu.",
        "",
        "Example: /gcd RELIANCE",
        "",
        "Replies use only the last completed local GCD Radar batch. If market data is not fresh, JOVADO will say so instead of showing an old confirmation.",
    ])


def _freshness_message(radar: dict) -> str:
    freshness = radar.get("freshness") or {}
    return "\n".join([
        "JOVADO • GCD data refresh pending",
        "",
        str(radar.get("message") or "The completed GCD Radar batch is not current yet."),
        f"Expected completed market date: {freshness.get('expected_market_date') or '—'}",
        f"Latest local price date: {freshness.get('latest_price_date') or '—'}",
        f"Latest GCD Radar run: {radar.get('data_as_of') or '—'}",
        "",
        "No old cycle confirmation is shown until the fresh after-market batch is ready.",
    ])


def _best_candidate(candidates: list[dict]) -> dict | None:
    if not candidates:
        return None
    stage_rank = {"READY_FOR_REVIEW": 0, "WATCH_CLOSELY": 1, "CYCLE_ONLY": 2}
    return sorted(
        candidates,
        key=lambda item: (
            0 if (item.get("cycle") or {}).get("state") == "ACTIVE" else 1,
            int((item.get("cycle") or {}).get("days_to_window") or 9999),
            stage_rank.get(str(item.get("stage")), 9),
            -float(item.get("priority") or 0),
        ),
    )[0]


def _quick_reply(candidate: dict, data_as_of: str) -> str:
    cycle = candidate.get("cycle") or {}
    technical = candidate.get("technical") or {}
    daily = technical.get("daily") or {}
    weekly = technical.get("weekly") or {}
    participation = candidate.get("participation") or {}
    pre_cycle = participation.get("pre_cycle_delivery") or {}
    delivery = participation.get("delivery") or {}
    volume = participation.get("volume") or {}
    obv = participation.get("obv") or {}
    cycle_state = "Active now" if cycle.get("state") == "ACTIVE" else "Upcoming"
    return "\n".join([
        "JOVADO • GCD Quick Check",
        "",
        str(candidate.get("symbol") or "SYMBOL"),
        f"Last confirmed close: {_price(daily.get('close'))}",
        f"Data through: {data_as_of}",
        "",
        f"GCD cycle: {cycle_state}",
        f"Start date: {cycle.get('anchor_date') or '—'}",
        f"Review window: {cycle.get('window_sessions') or 15} trading sessions",
        f"Historical evidence: {cycle.get('sample_years') or 0} years · {float(cycle.get('win_rate_pct') or 0):.0f}% win",
        f"Seasonality: {_readable((candidate.get('seasonality') or {}).get('status'))}",
        f"Daily / Weekly: {_readable(daily.get('cycle_alignment'))} / {_readable(weekly.get('cycle_alignment'))}",
        "",
        f"Pre-cycle delivery: {_pre_cycle_delivery_text(pre_cycle)}",
        f"Current delivery: {_current_delivery_text(delivery)}",
        f"Volume: {volume.get('vs_own_20d') if volume.get('vs_own_20d') is not None else '—'}× own 20D · OBV: {_readable(obv.get('trend'))}",
        f"Status: {_readable(candidate.get('stage'))}",
        "",
        "Research only — review the live chart before any decision.",
    ])


def _full_reply(candidate: dict, data_as_of: str) -> str:
    cycle = candidate.get("cycle") or {}
    technical = candidate.get("technical") or {}
    daily = technical.get("daily") or {}
    weekly = technical.get("weekly") or {}
    participation = candidate.get("participation") or {}
    delivery = participation.get("delivery") or {}
    pre_cycle = participation.get("pre_cycle_delivery") or {}
    volume = participation.get("volume") or {}
    obv = participation.get("obv") or {}
    reaction = participation.get("reaction") or {}
    cycle_state = "Active now" if cycle.get("state") == "ACTIVE" else "Upcoming"
    return "\n".join([
        "JOVADO • GCD Research Detail",
        "",
        str(candidate.get("symbol") or "SYMBOL"),
        f"Last confirmed close: {_price(daily.get('close'))}",
        f"Data through: {data_as_of}",
        "",
        "Cycle",
        f"• State: {cycle_state}",
        f"• Start date: {cycle.get('anchor_date') or '—'}",
        f"• Review window: {cycle.get('window_sessions') or 15} trading sessions",
        f"• Historical evidence: {cycle.get('sample_years') or 0} years · {float(cycle.get('win_rate_pct') or 0):.0f}% win · {float(cycle.get('average_return_pct') or 0):+.2f}% average",
        "",
        "Confirmation",
        f"• Seasonality: {_readable((candidate.get('seasonality') or {}).get('status'))}",
        f"• Daily / Weekly: {_readable(daily.get('cycle_alignment'))} / {_readable(weekly.get('cycle_alignment'))}",
        f"• Daily RSI / Weekly RSI: {daily.get('rsi14') if daily.get('rsi14') is not None else '—'} / {weekly.get('rsi14') if weekly.get('rsi14') is not None else '—'}",
        "",
        "Participation before cycle",
        f"• Pre-cycle delivery: {_pre_cycle_delivery_text(pre_cycle)}",
        f"• 5D / 15D / 20D delivery: {pre_cycle.get('avg_5d_pct') if pre_cycle.get('avg_5d_pct') is not None else '—'}% / {pre_cycle.get('avg_15d_pct') if pre_cycle.get('avg_15d_pct') is not None else '—'}% / {pre_cycle.get('avg_20d_pct') if pre_cycle.get('avg_20d_pct') is not None else '—'}%",
        f"• 5D / 15D versus own 20D: {pre_cycle.get('five_vs_20d') if pre_cycle.get('five_vs_20d') is not None else '—'}× / {pre_cycle.get('fifteen_vs_20d') if pre_cycle.get('fifteen_vs_20d') is not None else '—'}×",
        f"• Current delivery: {_current_delivery_text(delivery)}",
        f"• Volume / OBV: {volume.get('vs_own_20d') if volume.get('vs_own_20d') is not None else '—'}× own 20D / {_readable(obv.get('trend'))}",
        f"• Price reaction: {_readable(reaction.get('label'))}",
        "",
        f"Research status: {_readable(candidate.get('stage'))}",
        "Research only — review the live chart before any decision.",
    ])


def _suggestion_markup(symbols: list[str]) -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": f"Quick {symbol}", "callback_data": f"gcd:q:{symbol}"},
                {"text": f"Full {symbol}", "callback_data": f"gcd:f:{symbol}"},
            ]
            for symbol in symbols
        ]
    }


def _authorised_recipient(db: Session, chat_id: str) -> TelegramRecipient | None:
    return db.scalar(select(TelegramRecipient).where(TelegramRecipient.chat_id == chat_id, TelegramRecipient.enabled.is_(True)))


def _record_reply(db: Session, recipient: TelegramRecipient, update_id: int, category: str, message: str, client: TelegramBotClient, *, markup: dict | None = None) -> bool:
    event_key = f"gcd-command:{update_id}"
    existing = db.scalar(select(TelegramDelivery).where(TelegramDelivery.event_key == event_key, TelegramDelivery.recipient_id == recipient.recipient_id))
    if existing and existing.status == "SENT":
        return False
    delivery = existing or TelegramDelivery(
        delivery_id=f"tgd_{uuid4().hex}", event_key=event_key, recipient_id=recipient.recipient_id,
        category=category, message_preview=message, status="QUEUED",
    )
    if not existing:
        db.add(delivery)
    delivery.category = category
    delivery.message_preview = message
    delivery.status = "QUEUED"
    delivery.error_message = None
    delivery.attempted_at = datetime.now(timezone.utc)
    db.flush()
    try:
        delivery.provider_message_id = client.send_message(recipient.chat_id, message, reply_markup=markup)
        delivery.status = "SENT"
        delivery.delivered_at = datetime.now(timezone.utc)
        return True
    except TelegramBotError as exc:
        delivery.status = "FAILED"
        delivery.error_message = str(exc)
        return False


def _reply_for_symbol(db: Session, symbol: str, full: bool) -> tuple[str, str, dict | None]:
    radar = get_gcd_cycle_radar(horizon_days=366, stage="all")
    if radar.get("status") != "READY":
        return "GCD_QUERY_WAITING", _freshness_message(radar), None
    candidates = [item for item in radar.get("candidates") or [] if str(item.get("symbol") or "").upper() == symbol]
    candidate = _best_candidate(candidates)
    if candidate is not None:
        message = _full_reply(candidate, str(radar.get("data_as_of") or "—")) if full else _quick_reply(candidate, str(radar.get("data_as_of") or "—"))
        return "GCD_QUERY_FULL" if full else "GCD_QUERY_QUICK", message, None

    symbols = list(db.scalars(select(Price.symbol).distinct().order_by(Price.symbol)).all())
    suggestions = suggest_symbols(symbol, symbols)
    if suggestions:
        return "GCD_QUERY_SUGGESTION", f"JOVADO • GCD research\n\nNo exact symbol found for “{symbol}”. Choose a confirmed symbol below; JOVADO will not guess a stock result.", _suggestion_markup(suggestions)
    return "GCD_QUERY_NOT_FOUND", f"JOVADO • GCD research\n\nNo listed symbol found for “{symbol}”. Try /gcd SYMBOL, for example /gcd RELIANCE.", None


def _command_from_update(update: dict) -> tuple[str, str, bool, str | None] | None:
    callback = update.get("callback_query")
    if isinstance(callback, dict):
        message = callback.get("message") or {}
        chat = message.get("chat") if isinstance(message, dict) else {}
        data = str(callback.get("data") or "")
        parts = data.split(":", 2)
        if len(parts) == 3 and parts[0] == "gcd" and parts[1] in {"q", "f"} and chat.get("id") is not None:
            return str(chat["id"]), _normalise_symbol(parts[2]), parts[1] == "f", str(callback.get("id") or "")
        return None
    message = update.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("chat"), dict):
        return None
    sender = message.get("from") or {}
    if isinstance(sender, dict) and sender.get("is_bot"):
        return None
    text = str(message.get("text") or "").strip()
    if _HELP_COMMAND.fullmatch(text):
        return str(message["chat"]["id"]), "", False, None
    match = _COMMAND.fullmatch(text)
    if not match:
        return None
    return str(message["chat"]["id"]), _normalise_symbol(match.group(1) or ""), bool(match.group(2)), None


def poll_gcd_commands(db: Session, token: str) -> dict[str, int]:
    """Process each newly received /gcd command exactly once."""
    cursor = db.get(TelegramBotCursor, CURSOR_KEY)
    if cursor is None:
        cursor = TelegramBotCursor(cursor_key=CURSOR_KEY, last_update_id=None)
        db.add(cursor)
        db.flush()
    client = TelegramBotClient(token)
    updates = client.get_updates(offset=(cursor.last_update_id + 1) if cursor.last_update_id is not None else None)
    counts = {"updates": len(updates), "replied": 0, "ignored": 0, "failed": 0}
    for update in sorted(updates, key=lambda item: int(item.get("update_id") or 0)):
        update_id = int(update.get("update_id") or 0)
        try:
            command = _command_from_update(update)
            callback = update.get("callback_query") if isinstance(update.get("callback_query"), dict) else None
            if callback and callback.get("id"):
                try:
                    client.answer_callback_query(str(callback["id"]))
                except TelegramBotError:
                    pass
            if command is None:
                counts["ignored"] += 1
            else:
                chat_id, symbol, full, _ = command
                recipient = _authorised_recipient(db, chat_id)
                if recipient is None:
                    counts["ignored"] += 1
                elif not symbol:
                    try:
                        client.send_chat_action(recipient.chat_id)
                    except TelegramBotError:
                        pass
                    if _record_reply(db, recipient, update_id, "GCD_QUERY_HELP", _help_message(), client):
                        counts["replied"] += 1
                    else:
                        counts["failed"] += 1
                else:
                    try:
                        # Telegram renders this as "JOVADO is typing…" while
                        # the local Radar batch is read. No second placeholder
                        # message is created in the user's chat.
                        client.send_chat_action(recipient.chat_id)
                    except TelegramBotError:
                        pass
                    category, message, markup = _reply_for_symbol(db, symbol, full)
                    if _record_reply(db, recipient, update_id, category, message, client, markup=markup):
                        counts["replied"] += 1
                    else:
                        counts["failed"] += 1
        except Exception:
            logger.exception("Telegram GCD command could not be processed", extra={"update_id": update_id})
            counts["failed"] += 1
        finally:
            if update_id:
                cursor.last_update_id = update_id
            db.commit()
    return counts
