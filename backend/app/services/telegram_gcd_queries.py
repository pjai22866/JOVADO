"""Safe, local Telegram replies for on-demand GCD research.

The worker only reads commands from enabled JOVADO recipients.  It uses the
already-completed GCD Radar batch, so a Telegram message can never trigger a
market download, a live calculation, an order, or a portfolio disclosure.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from difflib import get_close_matches
import logging
import re
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.prices import Price
from app.db.models.gcd_cycle_radar import GcdCycleRadarCandidate, GcdCycleRadarRun
from app.db.models.telegram import TelegramBotCursor, TelegramCommandSession, TelegramDelivery, TelegramRecipient
from app.services.market_data_freshness import market_source_freshness
from app.services.telegram_bot import TelegramBotClient, TelegramBotError


CURSOR_KEY = "GCD_COMMANDS"
_COMMAND = re.compile(r"^/?gcd(?:@\w+)?(?:\s+([A-Za-z0-9&._-]+))?(?:\s+(full))?\s*$", re.IGNORECASE)
_HELP_COMMAND = re.compile(r"^/?(?:help|start|menu)(?:@\w+)?\s*$", re.IGNORECASE)
_EXIT_COMMAND = re.compile(r"^/?exit(?:@\w+)?\s*$", re.IGNORECASE)
_SYMBOL = re.compile(r"^[A-Za-z0-9&._-]{1,32}$")
logger = logging.getLogger(__name__)

# This is intentionally a real menu, not a list of future promises.  New
# commands join only once their backend logic and privacy rules exist.
TELEGRAM_COMMANDS = [
    {"command": "gcd", "description": "Start GCD mode or check a symbol"},
    {"command": "menu", "description": "Show available JOVADO research modes"},
    {"command": "exit", "description": "Exit the active research mode"},
    {"command": "help", "description": "Show GCD command help"},
]


def _readable(value: object | None) -> str:
    return str(value or "Unavailable").replace("_", " ").title()


def _price(value: object | None) -> str:
    try:
        return f"₹{float(value):,.2f}"
    except (TypeError, ValueError):
        return "Unavailable"


def _date(value: object | None) -> str:
    """One compact date format across mobile research replies."""
    if not value:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%d-%m-%y")
    if isinstance(value, date):
        return value.strftime("%d-%m-%y")
    raw = str(value)
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).strftime("%d-%m-%y")
    except ValueError:
        try:
            return date.fromisoformat(raw[:10]).strftime("%d-%m-%y")
        except ValueError:
            return raw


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
        "JOVADO • Research menu",
        "",
        "1. Type /gcd to start GCD mode.",
        "2. Send a stock symbol, for example RELIANCE.",
        "3. Keep sending symbols until /exit.",
        "",
        "Direct: /gcd RELIANCE",
        "Detailed: /gcd RELIANCE full",
        "Use /menu any time to see the active options.",
        "",
        "GCD replies use the last completed local Radar batch. If market data is not fresh, JOVADO says so instead of showing an old confirmation.",
    ])


def _freshness_message(radar: dict) -> str:
    freshness = radar.get("freshness") or {}
    return "\n".join([
        "JOVADO • GCD data refresh pending",
        "",
        str(radar.get("message") or "The completed GCD Radar batch is not current yet."),
        f"Expected completed market date: {_date(freshness.get('expected_market_date'))}",
        f"Latest local price date: {_date(freshness.get('latest_price_date'))}",
        f"Latest GCD Radar run: {_date(radar.get('data_as_of'))}",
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


def _returns_summary(cycle: dict) -> str:
    """Show the evidence behind a saved cycle without inventing any values."""
    rows = [item for item in (cycle.get("annual_results") or []) if isinstance(item, dict)]
    values = [float(item["intended_return_pct"]) for item in rows if item.get("intended_return_pct") is not None]
    wins = sum(value > 0 for value in values)
    losses = sum(value <= 0 for value in values)
    if not values:
        return "Historical detail will be available after the next completed GCD Radar refresh."
    ratio = "∞" if losses == 0 else f"{wins / losses:.2f}"
    average = sum(values) / len(values)
    sorted_values = sorted(values)
    midpoint = len(sorted_values) // 2
    median = sorted_values[midpoint] if len(sorted_values) % 2 else (sorted_values[midpoint - 1] + sorted_values[midpoint]) / 2
    return "\n".join([
        f"Years: {len(values)} · Positive / Negative: {wins} / {losses}",
        f"Win / Loss: {wins / len(values) * 100:.0f}% / {losses / len(values) * 100:.0f}% · Ratio: {ratio}",
        f"Average / Median: {average:+.2f}% / {median:+.2f}%",
        f"Best / Worst: {max(values):+.2f}% / {min(values):+.2f}%",
    ])


def _seasonality_summary(candidate: dict) -> str:
    cycle = candidate.get("cycle") or {}
    seasonality = candidate.get("seasonality") or {}
    direction = str(cycle.get("direction") or "bullish").lower()
    rows = [item for item in (seasonality.get("all_months") or []) if isinstance(item, dict)]
    if not rows:
        return "Seasonality history will be available after the next completed GCD Radar refresh."

    def score(row: dict) -> tuple[float, float, float]:
        average = float(row.get("average_return_pct") or 0)
        directional = average if direction == "bullish" else -average
        return (directional, float(row.get("win_rate_pct") or 0), float(row.get("median_return_pct") or 0))

    favorable = [row for row in rows if score(row)[0] > 0]
    top = sorted(favorable or rows, key=score, reverse=True)[:3]
    window_rows = [item for item in (seasonality.get("months") or []) if isinstance(item, dict)]
    window = " · ".join(str(item.get("month_name")) for item in window_rows if item.get("month_name")) or "—"
    lines = [
        f"Current cycle seasonal read: {_readable(seasonality.get('status'))}",
        f"Cycle-window months: {window}",
        "",
        "Historically favourable months",
    ]
    for row in top:
        positive = row.get("positive_years")
        negative = row.get("negative_years")
        if positive is None or negative is None:
            positive = f"{round(float(row.get('win_rate_pct') or 0) / 100 * int(row.get('years') or 0))}"
            negative = "—"
        lines.extend([
            f"• {row.get('month_name')}: {float(row.get('win_rate_pct') or 0):.0f}% win · {float(row.get('average_return_pct') or 0):+.2f}% avg",
            f"  Positive / Negative: {positive} / {negative} · Median {float(row.get('median_return_pct') or 0):+.2f}%",
            f"  Best / Worst: {float(row.get('best_return_pct') or 0):+.2f}% / {float(row.get('worst_return_pct') or 0):+.2f}%",
        ])
    lines.extend(["", "Historical context only — it is not a trade recommendation."])
    return "\n".join(lines)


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
        "JOVADO • GCD",
        "",
        str(candidate.get("symbol") or "SYMBOL"),
        f"Last confirmed close: {_price(daily.get('close'))}",
        f"Data through: {_date(data_as_of)}",
        "",
        f"GCD cycle: {cycle_state}",
        f"Start date: {_date(cycle.get('anchor_date'))}",
        f"Review window: {cycle.get('window_sessions') or 15} trading sessions",
        f"Cycle evidence: {cycle.get('sample_years') or 0} years · {float(cycle.get('win_rate_pct') or 0):.0f}% win",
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
        "JOVADO • GCD Research",
        "",
        str(candidate.get("symbol") or "SYMBOL"),
        f"Last confirmed close: {_price(daily.get('close'))}",
        f"Data through: {_date(data_as_of)}",
        "",
        "Cycle",
        f"• State: {cycle_state}",
        f"• Start date: {_date(cycle.get('anchor_date'))}",
        f"• Review window: {cycle.get('window_sessions') or 15} trading sessions",
        _returns_summary(cycle),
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


def _cycle_history_reply(candidate: dict, data_as_of: str) -> str:
    cycle = candidate.get("cycle") or {}
    return "\n".join([
        "JOVADO • GCD Cycle History",
        "",
        str(candidate.get("symbol") or "SYMBOL"),
        f"Data through: {_date(data_as_of)}",
        f"Cycle: {_readable(cycle.get('direction'))} · {_date(cycle.get('anchor_date'))}",
        f"Review window: {cycle.get('window_sessions') or 15} trading sessions",
        "",
        _returns_summary(cycle),
        "",
        "Cycle history and seasonality are shown separately so their evidence is never mixed.",
        "Research only — review the live chart before any decision.",
    ])


def _seasonality_reply(candidate: dict, data_as_of: str) -> str:
    return "\n".join([
        "JOVADO • GCD Seasonality",
        "",
        str(candidate.get("symbol") or "SYMBOL"),
        f"Data through: {_date(data_as_of)}",
        "",
        _seasonality_summary(candidate),
        "",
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


def _result_markup(symbol: str) -> dict:
    """Keep the short result short; detailed evidence is only one tap away."""
    return {
        "inline_keyboard": [
            [
                {"text": "Cycle history", "callback_data": f"gcd:h:{symbol}"},
                {"text": "Seasonality", "callback_data": f"gcd:s:{symbol}"},
            ],
            [
                {"text": "Full research", "callback_data": f"gcd:f:{symbol}"},
                {"text": "Exit GCD mode", "callback_data": "gcd:x"},
            ],
        ]
    }


def _authorised_personal_recipient(db: Session, sender_id: str, chat_id: str, chat_type: str) -> TelegramRecipient | None:
    """Route every research reply to its owner's direct chat, never a group."""
    if chat_type == "private":
        return db.scalar(select(TelegramRecipient).where(
            TelegramRecipient.chat_id == chat_id,
            TelegramRecipient.recipient_type == "PERSONAL",
            TelegramRecipient.enabled.is_(True),
        ))
    return db.scalar(select(TelegramRecipient).where(
        TelegramRecipient.chat_id == sender_id,
        TelegramRecipient.recipient_type == "PERSONAL",
        TelegramRecipient.enabled.is_(True),
    ))


def _set_gcd_mode(db: Session, sender_id: str, recipient: TelegramRecipient, *, last_symbol: str | None = None) -> None:
    session = db.get(TelegramCommandSession, sender_id)
    if session is None:
        session = TelegramCommandSession(telegram_user_id=sender_id, recipient_id=recipient.recipient_id, mode="GCD")
        db.add(session)
    session.recipient_id = recipient.recipient_id
    session.mode = "GCD"
    if last_symbol:
        session.last_symbol = last_symbol
    db.flush()


def _clear_mode(db: Session, sender_id: str) -> None:
    session = db.get(TelegramCommandSession, sender_id)
    if session:
        session.mode = None
        db.flush()


def _is_gcd_mode(db: Session, sender_id: str) -> bool:
    session = db.get(TelegramCommandSession, sender_id)
    return bool(session and session.mode == "GCD")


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


def _saved_candidate(db: Session, symbol: str) -> tuple[dict | None, dict]:
    """Read one saved symbol record rather than scanning the entire Radar."""
    run = db.scalar(select(GcdCycleRadarRun).order_by(GcdCycleRadarRun.as_of_date.desc()).limit(1))
    if run is None:
        return None, {"status": "WAITING_FOR_REFRESH", "message": "Cycle Radar will appear after the next completed after-market refresh.", "freshness": {}}
    freshness = market_source_freshness()
    data_as_of = run.as_of_date.isoformat()
    if not freshness.get("fresh") or freshness.get("latest_price_date") != data_as_of:
        return None, {
            "status": "STALE",
            "message": freshness.get("reason") or "GCD confirmation is paused until the next completed after-market Radar refresh.",
            "data_as_of": data_as_of,
            "freshness": freshness,
        }
    stored = db.scalar(select(GcdCycleRadarCandidate).where(
        GcdCycleRadarCandidate.as_of_date == run.as_of_date,
        GcdCycleRadarCandidate.symbol == symbol,
    ))
    if stored is None:
        return None, {"status": "READY", "data_as_of": data_as_of, "freshness": freshness}
    payload = stored.payload if isinstance(stored.payload, dict) else {}
    candidates = payload.get("candidates") if "candidates" in payload else [payload]
    return _best_candidate([item for item in candidates if isinstance(item, dict)]), {
        "status": "READY", "data_as_of": data_as_of, "freshness": freshness,
    }


def _reply_for_symbol(db: Session, symbol: str, view: str = "quick") -> tuple[str, str, dict | None]:
    candidate, radar = _saved_candidate(db, symbol)
    if radar.get("status") != "READY":
        return "GCD_QUERY_WAITING", _freshness_message(radar), None
    if candidate is not None:
        data_as_of = str(radar.get("data_as_of") or "—")
        if view == "full":
            message, category = _full_reply(candidate, data_as_of), "GCD_QUERY_FULL"
        elif view == "history":
            message, category = _cycle_history_reply(candidate, data_as_of), "GCD_QUERY_CYCLE_HISTORY"
        elif view == "seasonality":
            message, category = _seasonality_reply(candidate, data_as_of), "GCD_QUERY_SEASONALITY"
        else:
            message, category = _quick_reply(candidate, data_as_of), "GCD_QUERY_QUICK"
        return category, message, _result_markup(symbol)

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


def _request_from_update(update: dict) -> dict | None:
    """Normalize one Telegram event while retaining sender and chat privacy."""
    callback = update.get("callback_query")
    if isinstance(callback, dict):
        message = callback.get("message") or {}
        chat = message.get("chat") if isinstance(message, dict) else {}
        sender = callback.get("from") or {}
        data = str(callback.get("data") or "")
        if not isinstance(chat, dict) or chat.get("id") is None or not isinstance(sender, dict) or sender.get("id") is None:
            return None
        parts = data.split(":", 2)
        if len(parts) >= 2 and parts[0] == "gcd" and parts[1] in {"q", "f", "h", "s", "x"}:
            return {
                "chat_id": str(chat["id"]), "chat_type": str(chat.get("type") or "private"), "sender_id": str(sender["id"]),
                "kind": "callback", "view": {"q": "quick", "f": "full", "h": "history", "s": "seasonality"}.get(parts[1]),
                "symbol": _normalise_symbol(parts[2]) if len(parts) == 3 else "", "callback_id": str(callback.get("id") or ""),
                "exit": parts[1] == "x",
            }
        return None

    message = update.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("chat"), dict):
        return None
    sender, chat = message.get("from") or {}, message["chat"]
    if not isinstance(sender, dict) or sender.get("is_bot") or sender.get("id") is None:
        return None
    text = str(message.get("text") or "").strip()
    base = {"chat_id": str(chat["id"]), "chat_type": str(chat.get("type") or "private"), "sender_id": str(sender["id"]), "callback_id": None}
    if _EXIT_COMMAND.fullmatch(text):
        return {**base, "kind": "exit", "symbol": "", "view": None, "exit": True}
    if _HELP_COMMAND.fullmatch(text):
        return {**base, "kind": "menu", "symbol": "", "view": None, "exit": False}
    match = _COMMAND.fullmatch(text)
    if match:
        symbol = _normalise_symbol(match.group(1) or "")
        return {**base, "kind": "gcd", "symbol": symbol, "view": "full" if match.group(2) else "quick", "exit": False}
    if _SYMBOL.fullmatch(text):
        return {**base, "kind": "symbol", "symbol": _normalise_symbol(text), "view": "quick", "exit": False}
    return None


def poll_gcd_commands(db: Session, token: str, *, wait_seconds: int = 0) -> dict[str, int]:
    """Process every approved research request once, always via private DM."""
    cursor = db.get(TelegramBotCursor, CURSOR_KEY)
    if cursor is None:
        cursor = TelegramBotCursor(cursor_key=CURSOR_KEY, last_update_id=None)
        db.add(cursor)
        db.flush()
    client = TelegramBotClient(token)
    updates = client.get_updates(offset=(cursor.last_update_id + 1) if cursor.last_update_id is not None else None, timeout_seconds=wait_seconds)
    counts = {"updates": len(updates), "replied": 0, "ignored": 0, "failed": 0}
    for update in sorted(updates, key=lambda item: int(item.get("update_id") or 0)):
        update_id = int(update.get("update_id") or 0)
        try:
            command = _request_from_update(update)
            callback = update.get("callback_query") if isinstance(update.get("callback_query"), dict) else None
            if callback and callback.get("id"):
                try:
                    client.answer_callback_query(str(callback["id"]))
                except TelegramBotError:
                    pass
            if command is None:
                counts["ignored"] += 1
            else:
                recipient = _authorised_personal_recipient(db, command["sender_id"], command["chat_id"], command["chat_type"])
                if recipient is None:
                    counts["ignored"] += 1
                elif command["exit"]:
                    _clear_mode(db, command["sender_id"])
                    if _record_reply(db, recipient, update_id, "GCD_MODE_EXIT", "JOVADO • Research menu\n\nGCD mode is closed. Type /menu when you want to start another research mode.", client):
                        counts["replied"] += 1
                    else:
                        counts["failed"] += 1
                elif command["kind"] == "menu":
                    try:
                        client.send_chat_action(recipient.chat_id)
                    except TelegramBotError:
                        pass
                    if _record_reply(db, recipient, update_id, "GCD_QUERY_HELP", _help_message(), client):
                        counts["replied"] += 1
                    else:
                        counts["failed"] += 1
                elif command["kind"] == "symbol" and not _is_gcd_mode(db, command["sender_id"]):
                    counts["ignored"] += 1
                elif command["kind"] == "gcd" and not command["symbol"]:
                    _set_gcd_mode(db, command["sender_id"], recipient)
                    if _record_reply(db, recipient, update_id, "GCD_MODE_STARTED", "JOVADO • GCD mode\n\nGCD mode is active. Send a stock symbol, for example RELIANCE.\n\nUse /exit when you are finished.", client):
                        counts["replied"] += 1
                    else:
                        counts["failed"] += 1
                else:
                    symbol = command["symbol"]
                    _set_gcd_mode(db, command["sender_id"], recipient, last_symbol=symbol)
                    try:
                        # Telegram renders this as "JOVADO is typing…" while
                        # the local Radar batch is read. No second placeholder
                        # message is created in the user's chat.
                        client.send_chat_action(recipient.chat_id)
                    except TelegramBotError:
                        pass
                    category, message, markup = _reply_for_symbol(db, symbol, str(command.get("view") or "quick"))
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
