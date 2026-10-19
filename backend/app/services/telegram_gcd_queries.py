"""Safe, local Telegram replies for on-demand GCD research.

The worker only reads commands from enabled JOVADO recipients.  Family-group
research uses Telegram callback alerts: the group sees no research details and
only the member who made the request can open their result.  All replies use
the already-completed GCD Radar batch, so a Telegram message can never trigger
a market download, a live calculation, an order, or a portfolio disclosure.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import logging
import re
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.prices import Price
from app.db.models.gcd_cycle_radar import GcdCycleRadarCandidate, GcdCycleRadarRun
from app.db.models.telegram import (
    TelegramBotCursor,
    TelegramCommandSession,
    TelegramDelivery,
    TelegramGroupCommandSession,
    TelegramPrivateResearchQuery,
    TelegramRecipient,
)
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
    """Offer only transparent local-universe suggestions, never a guess."""
    clean = _normalise_symbol(query)
    if not clean:
        return []
    prefix = [symbol for symbol in symbols if symbol.startswith(clean)]
    contains = [symbol for symbol in symbols if clean in symbol and symbol not in prefix]
    # A fuzzy spelling match can point to a different real company (for
    # example, a partial Deep Industries query previously suggested an
    # unrelated symbol).  Suggestions are deliberately limited to entries in
    # JOVADO's own price universe which visibly contain what the user typed.
    return (prefix + contains)[:3]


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
    validation = candidate.get("validation") or cycle.get("validation") or {}
    regime = candidate.get("market_regime") or {}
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
        f"Held-out validation: {_readable(validation.get('status'))}",
        f"Market regime: {_readable(regime.get('overall'))}",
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
    validation = candidate.get("validation") or cycle.get("validation") or {}
    risk = candidate.get("risk_profile") or cycle.get("risk_profile") or {}
    regime = candidate.get("market_regime") or {}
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
        f"• Held-out validation: {_readable(validation.get('status'))} · {validation.get('test_years') if validation.get('test_years') is not None else '—'} year(s) · {validation.get('test_win_rate_pct') if validation.get('test_win_rate_pct') is not None else '—'}% win",
        f"• Historical range: {_readable(risk.get('status'))} · median / worst adverse {risk.get('median_adverse_pct') if risk.get('median_adverse_pct') is not None else '—'}% / {risk.get('worst_adverse_pct') if risk.get('worst_adverse_pct') is not None else '—'}%",
        "",
        "Confirmation",
        f"• Seasonality: {_readable((candidate.get('seasonality') or {}).get('status'))}",
        f"• Daily / Weekly: {_readable(daily.get('cycle_alignment'))} / {_readable(weekly.get('cycle_alignment'))}",
        f"• Daily RSI / Weekly RSI: {daily.get('rsi14') if daily.get('rsi14') is not None else '—'} / {weekly.get('rsi14') if weekly.get('rsi14') is not None else '—'}",
        f"• Market / Sector regime: {_readable((regime.get('market') or {}).get('status'))} / {_readable((regime.get('sector') or {}).get('status'))}",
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


def _group_private_result_markup(query_id: str) -> dict:
    """Buttons open a Telegram-only alert, never a public group response."""
    return {
        "inline_keyboard": [
            [
                {"text": "View my private result", "callback_data": f"gcd:p:{query_id}:q"},
            ],
            [
                {"text": "Cycle evidence", "callback_data": f"gcd:p:{query_id}:c"},
                {"text": "Seasonality", "callback_data": f"gcd:p:{query_id}:s"},
            ],
            [
                {"text": "Participation", "callback_data": f"gcd:p:{query_id}:d"},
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

    # A personal /gcd request creates this binding.  Telegram uses a person's
    # user id as the message sender in a group, while their direct-chat id is
    # a separately configured recipient.  Resolve through the durable session
    # first so a family-group request is safely delivered only to that
    # person's private JOVADO chat.
    session = db.get(TelegramCommandSession, sender_id)
    if session is not None:
        recipient = db.get(TelegramRecipient, session.recipient_id)
        if recipient and recipient.recipient_type == "PERSONAL" and recipient.enabled:
            return recipient

    # Backward-compatible path for an existing installation where the direct
    # chat id already equals the Telegram sender id.
    return db.scalar(select(TelegramRecipient).where(
        TelegramRecipient.chat_id == sender_id,
        TelegramRecipient.recipient_type == "PERSONAL",
        TelegramRecipient.enabled.is_(True),
    ))


def _authorised_group_recipient(db: Session, chat_id: str) -> TelegramRecipient | None:
    """Return a configured family group for a non-sensitive setup reply."""
    return db.scalar(select(TelegramRecipient).where(
        TelegramRecipient.chat_id == chat_id,
        TelegramRecipient.recipient_type == "GROUP",
        TelegramRecipient.enabled.is_(True),
    ))


def _private_setup_message() -> str:
    """Explain the one-time private binding without leaking research data."""
    return "\n".join([
        "JOVADO • Private GCD setup",
        "",
        "I received your request. GCD research stays private, so its result is sent only to your personal JOVADO Alert chat.",
        "",
        "One-time setup:",
        "1. Open JOVADO Alert in a private chat.",
        "2. Send /gcd once.",
        "3. Return here and use /gcd@jovado_jaimin_bot, then type a symbol.",
        "",
        "After that, I will acknowledge the request here and send the research result privately.",
    ])


def _group_mode_started_message() -> str:
    """Confirm group input without putting GCD research in the group."""
    return "\n".join([
        "JOVADO • GCD ready",
        "",
        "Type one stock symbol here — for example RELIANCE or DEEPINDS.",
        "JOVADO will put a private-view button in this group. Only you can open your result.",
        "If Telegram does not pass bare text through, use /gcd RELIANCE directly.",
    ])


def _group_private_result_message(symbol: str) -> str:
    return "\n".join([
        "JOVADO • Private GCD result ready",
        "",
        symbol,
        "Tap a button below to view the result privately.",
        "Only the member who requested it can open it.",
    ])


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


def _set_group_gcd_mode(db: Session, sender_id: str, group_chat_id: str) -> None:
    key = {"telegram_user_id": sender_id, "group_chat_id": group_chat_id}
    session = db.get(TelegramGroupCommandSession, key)
    if session is None:
        session = TelegramGroupCommandSession(**key, mode="GCD")
        db.add(session)
    session.mode = "GCD"
    db.flush()


def _clear_group_gcd_mode(db: Session, sender_id: str, group_chat_id: str) -> None:
    session = db.get(TelegramGroupCommandSession, {"telegram_user_id": sender_id, "group_chat_id": group_chat_id})
    if session:
        session.mode = None
        db.flush()


def _is_group_gcd_mode(db: Session, sender_id: str, group_chat_id: str) -> bool:
    session = db.get(TelegramGroupCommandSession, {"telegram_user_id": sender_id, "group_chat_id": group_chat_id})
    return bool(session and session.mode == "GCD")


def _create_private_group_query(db: Session, sender_id: str, group_chat_id: str, symbol: str) -> TelegramPrivateResearchQuery:
    query = TelegramPrivateResearchQuery(
        query_id=f"gp_{uuid4().hex[:20]}",
        telegram_user_id=sender_id,
        group_chat_id=group_chat_id,
        symbol=symbol,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
    )
    db.add(query)
    db.flush()
    return query


def _alert_text(lines: list[str]) -> str:
    """Telegram private callback alerts have a strict 200-character limit."""
    text = "\n".join(line for line in lines if line).strip()
    return text if len(text) <= 200 else f"{text[:197].rstrip()}…"


def _private_group_result_alert(db: Session, query: TelegramPrivateResearchQuery, view: str) -> str:
    candidate, radar = _saved_candidate(db, query.symbol)
    if radar.get("status") != "READY":
        return _alert_text([
            f"{query.symbol} • refresh pending",
            f"Expected market date: {_date((radar.get('freshness') or {}).get('expected_market_date'))}",
            "Try again after the completed GCD Radar refresh.",
        ])
    if candidate is None:
        symbols = list(db.scalars(select(Price.symbol).distinct().order_by(Price.symbol)).all())
        suggestions = suggest_symbols(query.symbol, symbols)
        suffix = f" Try: {', '.join(suggestions)}." if suggestions else " Send /gcd with a listed symbol."
        return _alert_text([f"No listed symbol found for {query.symbol}.{suffix}"])

    cycle = candidate.get("cycle") or {}
    technical = candidate.get("technical") or {}
    daily = technical.get("daily") or {}
    weekly = technical.get("weekly") or {}
    seasonality = candidate.get("seasonality") or {}
    participation = candidate.get("participation") or {}
    data_as_of = str(radar.get("data_as_of") or "—")
    if view == "c":
        return _alert_text([
            f"{query.symbol} • Cycle evidence",
            f"{_readable(cycle.get('state'))} · starts {_date(cycle.get('anchor_date'))}",
            f"{cycle.get('window_sessions') or '—'} sessions · {cycle.get('sample_years') or '—'} years",
            f"Win rate {cycle.get('win_rate_pct') or '—'}% · median {cycle.get('median_return_pct') or '—'}%",
            f"Data through {_date(data_as_of)}",
        ])
    if view == "s":
        months = seasonality.get("months") or []
        names = ", ".join(str(item.get("month_name")) for item in months[:3] if item.get("month_name")) or "No strong month"
        return _alert_text([
            f"{query.symbol} • Seasonality",
            f"{_readable(seasonality.get('status'))}",
            f"Favourable months: {names}",
            f"Data through {_date(data_as_of)}",
        ])
    if view == "d":
        pre_cycle = participation.get("pre_cycle_delivery") or {}
        delivery = participation.get("delivery") or {}
        volume = participation.get("volume") or {}
        obv = participation.get("obv") or {}
        return _alert_text([
            f"{query.symbol} • Participation",
            f"Pre-cycle delivery: {_readable(pre_cycle.get('signal'))}",
            f"Current delivery: {_readable(delivery.get('trend'))}",
            f"Volume: {volume.get('vs_own_20d') if volume.get('vs_own_20d') is not None else '—'}× own 20D · OBV {_readable(obv.get('trend'))}",
            f"Data through {_date(data_as_of)}",
        ])
    return _alert_text([
        f"{query.symbol} • GCD · {_date(data_as_of)}",
        f"Close {_price(daily.get('close'))}",
        f"{_readable(cycle.get('state'))} · {_date(cycle.get('anchor_date'))}",
        f"{cycle.get('sample_years') or '—'}y · {cycle.get('win_rate_pct') or '—'}% win · {_readable(seasonality.get('status'))}",
        f"D/W: {_readable(daily.get('cycle_alignment'))} / {_readable(weekly.get('cycle_alignment'))}",
        f"Status: {_readable(candidate.get('stage'))}",
    ])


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
        parts = data.split(":")
        if len(parts) == 4 and parts[0] == "gcd" and parts[1] == "p" and parts[3] in {"q", "c", "s", "d"}:
            return {
                "chat_id": str(chat["id"]), "chat_type": str(chat.get("type") or "private"), "sender_id": str(sender["id"]),
                "kind": "private_group_result", "query_id": parts[2], "view": parts[3], "symbol": "",
                "callback_id": str(callback.get("id") or ""), "exit": False,
            }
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
    """Process direct GCD research and private, per-member family-group results."""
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
            if callback and callback.get("id") and (command is None or command.get("kind") != "private_group_result"):
                try:
                    client.answer_callback_query(str(callback["id"]))
                except TelegramBotError:
                    pass
            if command is None:
                counts["ignored"] += 1
            elif command["kind"] == "private_group_result":
                query = db.get(TelegramPrivateResearchQuery, command["query_id"])
                now = datetime.now(timezone.utc)
                is_owner = bool(
                    query
                    and query.telegram_user_id == command["sender_id"]
                    and query.group_chat_id == command["chat_id"]
                    and query.expires_at >= now
                )
                try:
                    alert = (
                        _private_group_result_alert(db, query, command["view"])
                        if is_owner and query is not None
                        else "This result is private to the member who requested it. Send /gcd to start your own check."
                    )
                    client.answer_callback_query(command["callback_id"], text=alert, show_alert=True)
                    counts["replied"] += 1
                except TelegramBotError:
                    counts["failed"] += 1
            else:
                # A configured group is fully self-contained: a member starts
                # GCD, enters a symbol, then opens only their own result via a
                # Telegram callback alert.  No private-chat binding is needed.
                group = _authorised_group_recipient(db, command["chat_id"]) if command["chat_type"] != "private" else None
                if group:
                    if command["exit"]:
                        _clear_group_gcd_mode(db, command["sender_id"], command["chat_id"])
                        message = "JOVADO • Research menu\n\nGCD mode is closed. Send /gcd whenever you want another private check."
                        category = "GCD_GROUP_MODE_EXIT"
                    elif command["kind"] == "menu":
                        message = "JOVADO • GCD in this group\n\nSend /gcd, then send a stock symbol. Your result is available only to you through a private-view button."
                        category = "GCD_GROUP_HELP"
                    elif command["kind"] == "gcd" and not command["symbol"]:
                        _set_group_gcd_mode(db, command["sender_id"], command["chat_id"])
                        message = _group_mode_started_message()
                        category = "GCD_GROUP_MODE_STARTED"
                    elif (command["kind"] == "gcd" and command["symbol"]) or (
                        command["kind"] == "symbol" and _is_group_gcd_mode(db, command["sender_id"], command["chat_id"])
                    ):
                        symbol = command["symbol"]
                        _set_group_gcd_mode(db, command["sender_id"], command["chat_id"])
                        query = _create_private_group_query(db, command["sender_id"], command["chat_id"], symbol)
                        message = _group_private_result_message(symbol)
                        category = "GCD_GROUP_PRIVATE_RESULT"
                        if _record_reply(db, group, update_id, category, message, client, markup=_group_private_result_markup(query.query_id)):
                            counts["replied"] += 1
                        else:
                            counts["failed"] += 1
                        continue
                    elif command["kind"] == "symbol":
                        message = "JOVADO • Choose a research mode\n\nStart with /gcd, then type one stock symbol, for example RELIANCE."
                        category = "GCD_GROUP_MODE_REQUIRED"
                    else:
                        counts["ignored"] += 1
                        continue
                    if _record_reply(db, group, update_id, category, message, client):
                        counts["replied"] += 1
                    else:
                        counts["failed"] += 1
                    continue

                recipient = _authorised_personal_recipient(db, command["sender_id"], command["chat_id"], command["chat_type"])
                if recipient is None:
                    # A group may safely receive one setup acknowledgement,
                    # but never a symbol result or a portfolio detail.
                    group = _authorised_group_recipient(db, command["chat_id"]) if command["chat_type"] != "private" else None
                    if group and command["kind"] in {"gcd", "menu"}:
                        if _record_reply(db, group, update_id, "GCD_PRIVATE_SETUP", _private_setup_message(), client):
                            counts["replied"] += 1
                        else:
                            counts["failed"] += 1
                    else:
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
                    message = (
                        "JOVADO • Choose a research mode\n\n"
                        "Start with /gcd, then type one stock symbol, for example RELIANCE. "
                        "Use /exit when you are finished."
                    )
                    if _record_reply(db, recipient, update_id, "GCD_MODE_REQUIRED", message, client):
                        counts["replied"] += 1
                    else:
                        counts["failed"] += 1
                elif command["kind"] == "gcd" and not command["symbol"]:
                    _set_gcd_mode(db, command["sender_id"], recipient)
                    if command["chat_type"] != "private":
                        group = _authorised_group_recipient(db, command["chat_id"])
                        if group:
                            _record_reply(db, group, update_id, "GCD_GROUP_ACK", _group_mode_started_message(), client)
                    try:
                        client.send_chat_action(recipient.chat_id)
                    except TelegramBotError:
                        pass
                    message = (
                        "JOVADO • GCD mode ready\n\n"
                        "Next: type any one stock symbol directly — for example RELIANCE or DEEPINDS.\n\n"
                        "I will show “typing…” while checking it and send the result here. "
                        "Keep checking symbols until /exit."
                    )
                    if _record_reply(db, recipient, update_id, "GCD_MODE_STARTED", message, client):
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
