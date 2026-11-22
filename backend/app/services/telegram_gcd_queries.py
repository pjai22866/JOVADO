"""Safe, local Telegram replies for on-demand GCD research.

The worker only reads commands from enabled JOVADO recipients. Family-group
research uses Telegram callback alerts: the group sees no research details and
only the member who made the request can open their result. All replies use
the already-completed GCD Radar batch, so a Telegram message can never trigger
a market download, a live calculation, an order, or a portfolio disclosure.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import logging
import re
from uuid import uuid4

import pandas as pd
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
from app.engines.research.delivery_snapshot import build_delivery_snapshot
from app.engines.research.seasonality import (
    MONTH_NAMES,
    get_monthly_seasonality_universe,
    get_stock_seasonality,
)
from app.services.market_data_freshness import market_source_freshness
from app.services.telegram_bot import TelegramBotClient, TelegramBotError


CURSOR_KEY = "GCD_COMMANDS"
_COMMAND = re.compile(r"^/?gcd(?:@\w+)?(?:\s+([A-Za-z0-9&._-]+))?(?:\s+(full))?\s*$", re.IGNORECASE)
_SEASONALITY_COMMAND = re.compile(r"^/?seasonality(?:@\w+)?(?:\s+(.*?))?\s*$", re.IGNORECASE)
_HELP_COMMAND = re.compile(r"^/?(?:help|start|menu)(?:@\w+)?\s*$", re.IGNORECASE)
_EXIT_COMMAND = re.compile(r"^/?exit(?:@\w+)?\s*$", re.IGNORECASE)
_SYMBOL = re.compile(r"^[A-Za-z0-9&._-]{1,32}$")
logger = logging.getLogger(__name__)

# This is intentionally a real menu, not a list of future promises.  New
# commands join only once their backend logic and privacy rules exist.
TELEGRAM_COMMANDS = [
    {"command": "live", "description": "Fresh intraday sector rotation vs Nifty"},
    {"command": "market", "description": "Latest verified market overview"},
    {"command": "flow", "description": "Delivery, volume and OBV for a stock"},
    {"command": "research", "description": "Combined dated stock research"},
    {"command": "gcd", "description": "Start GCD mode or check a symbol"},
    {"command": "seasonality", "description": "Check monthly history for a stock"},
    {"command": "menu", "description": "Show available TradON research modes"},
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


def _signal_icon(value: object | None) -> str:
    """Use clear status markers because Telegram text has no colour API."""
    normalized = str(value or "").strip().upper().replace(" ", "_")
    if normalized in {"ALIGNED", "VALIDATED", "SUPPORTIVE", "RISING", "ACCUMULATION", "READY", "READY_FOR_REVIEW", "ACTIVE", "BUILDING", "CONFIRMED", "CLEAN"}:
        return "🟢"
    if normalized in {"PARTIAL", "MIXED", "NEUTRAL", "WATCH_CLOSELY", "WATCHING", "WAIT", "UPCOMING", "STABLE", "CAUTION", "RECOVERED", "CYCLE_ONLY"}:
        return "🟡"
    if normalized in {"CONFLICTING", "AGAINST", "FALLING", "BEARISH", "DISTRIBUTION", "FAILED", "DOWN", "NOT_ALIGNED"}:
        return "🔴"
    return "⚪"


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


def _research_verdict(candidate: dict) -> str:
    """Give one factual, non-trading conclusion for the full GCD reply.

    The verdict deliberately summarizes only the saved research status.  It
    never turns the GCD result into a buy/sell instruction, price level or
    portfolio action; the detailed evidence immediately below remains the
    source of truth for review.
    """
    stage = str(candidate.get("stage") or "").strip().upper()
    validation = candidate.get("validation") or (candidate.get("cycle") or {}).get("validation") or {}
    technical = candidate.get("technical") or {}
    daily = technical.get("daily") or {}
    weekly = technical.get("weekly") or {}
    seasonality = candidate.get("seasonality") or {}
    participation = candidate.get("participation") or {}
    delivery = participation.get("delivery") or {}
    obv = participation.get("obv") or {}

    if stage == "READY_FOR_REVIEW":
        fully_confirmed = (
            str(validation.get("status") or "").upper() == "VALIDATED"
            and str(seasonality.get("status") or "").upper() == "ALIGNED"
            and str(daily.get("cycle_alignment") or "").upper() == "ALIGNED"
            and str(weekly.get("cycle_alignment") or "").upper() == "ALIGNED"
            and str(delivery.get("trend") or "").upper() in {"RISING", "BUILDING", "ACCUMULATION"}
            and str(obv.get("trend") or "").upper() in {"RISING", "ACCUMULATION"}
        )
        if fully_confirmed:
            return "🟢 REVIEW READY — validated cycle; Seasonality, Daily/Weekly and participation support it."
        return "🟢 REVIEW READY — saved cycle evidence and current confirmation support further chart review."
    if stage in {"WATCH_CLOSELY", "WATCHING"}:
        return "🟡 WATCH CLOSELY — historical cycle exists, but current confirmation is mixed."
    if stage == "CYCLE_ONLY":
        return "🔴 CYCLE ONLY — historical cycle exists, but current confirmation is insufficient."
    return "⚪ DATA WAITING — verdict will be available after the next fresh GCD Radar record."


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
        "TradON • Research menu",
        "",
        "Market: /market — verified indices and Flow Watch.",
        "Live: /live — fresh sector rotation vs Nifty during market hours.",
        "Flow: /flow — then symbols; Delivery, OBV and structure.",
        "Combined: /research — then symbols; Flow + Seasonality + GCD.",
        "",
        "GCD",
        "• /gcd — then send symbols until /exit.",
        "• Direct: /gcd RELIANCE · detailed: /gcd RELIANCE full",
        "",
        "Seasonality",
        "• /seasonality — then send symbols until /exit.",
        "• Direct: /seasonality RELIANCE",
        "• Liquid planner: /seasonality plan",
        "• Final shortlist: /seasonality plan focus",
        "• Other planner views: /seasonality plan all · /seasonality plan bearish",
        "",
        "Personal chat: after selecting a mode, type only a stock symbol.",
        "Family group: use the direct command, for example /seasonality RELIANCE, so the result stays visible only to you.",
        "",
        "All replies use completed local history only. Research context — never an automatic trade call.",
    ])


def _freshness_message(radar: dict) -> str:
    freshness = radar.get("freshness") or {}
    return "\n".join([
        "TradON • GCD data refresh pending",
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
    """Build the approved TAOS-style Seasonality mini card.

    This is intentionally much shorter than the historical month-by-month
    table.  It keeps the actual seasonal edge, evidence size and current
    supporting context visible, while the complete history remains in the
    web workspace rather than being hidden or discarded.
    """
    cycle = candidate.get("cycle") or {}
    seasonality = candidate.get("seasonality") or {}
    technical = candidate.get("technical") or {}
    daily = technical.get("daily") or {}
    weekly = technical.get("weekly") or {}
    participation = candidate.get("participation") or {}
    delivery = participation.get("delivery") or {}
    obv = participation.get("obv") or {}
    direction = str(cycle.get("direction") or "bullish").lower()
    rows = [item for item in (seasonality.get("all_months") or []) if isinstance(item, dict)]
    if not rows:
        return "Seasonality history will be available after the next completed GCD Radar refresh."

    def score(row: dict) -> tuple[float, float, float]:
        average = float(row.get("average_return_pct") or 0)
        directional = average if direction == "bullish" else -average
        return (directional, float(row.get("win_rate_pct") or 0), float(row.get("median_return_pct") or 0))

    favorable = [row for row in rows if score(row)[0] > 0]
    top = sorted(favorable or rows, key=score, reverse=True)[0]
    weak = sorted(rows, key=score)[0]
    window_rows = [item for item in (seasonality.get("months") or []) if isinstance(item, dict)]
    window = " / ".join(str(item.get("month_name")) for item in window_rows if item.get("month_name")) or str(top.get("month_name") or "—")
    cycle_state = "Active now" if cycle.get("state") == "ACTIVE" else "Upcoming"
    status = seasonality.get("status")
    lines = [
        "▸ SEASONAL EDGE",
        f"Historical result: {_signal_icon(status)} {float(top.get('average_return_pct') or 0):+.2f}% avg · {float(top.get('win_rate_pct') or 0):.0f}% win",
        f"Evidence: {top.get('years') or 0} completed years · Cycle months: {window}",
        f"Best / weak month: {top.get('month_name') or '—'} {float(top.get('average_return_pct') or 0):+.2f}% / {weak.get('month_name') or '—'} {float(weak.get('average_return_pct') or 0):+.2f}%",
        "",
        "▸ CURRENT CONFIRMATION",
        f"Delivery & OBV: {_signal_icon(delivery.get('trend'))} {_readable(delivery.get('trend'))} / {_signal_icon(obv.get('trend'))} {_readable(obv.get('trend'))}",
        f"Daily / Weekly: {_signal_icon(daily.get('cycle_alignment'))} {_readable(daily.get('cycle_alignment'))} / {_signal_icon(weekly.get('cycle_alignment'))} {_readable(weekly.get('cycle_alignment'))}",
        f"GCD timing: {_signal_icon(cycle.get('state'))} {cycle_state} · {_date(cycle.get('anchor_date'))}",
        "",
    ]
    if status == "ALIGNED":
        lines.append("💡 Seasonal history supports this cycle. Confirm the live chart before any decision.")
    elif status == "PARTIAL":
        lines.append("💡 Some seasonal months support this cycle; review the live chart carefully.")
    else:
        lines.append("💡 Seasonal history does not support this cycle strongly; keep it on watch only.")
    return "\n".join(lines)


def _seasonality_tradable(candidate: dict) -> bool:
    price = candidate.get("price") or {}
    liquidity = ((candidate.get("delivery") or {}).get("liquidity") or {})
    try:
        return float(price.get("close") or 0) >= 20 and float(liquidity.get("avg_turnover_20d") or 0) >= 5_000_000
    except (TypeError, ValueError):
        return False


def _seasonality_matches(filters: dict) -> tuple[list[dict], dict]:
    """Apply the Telegram controls to the same shared Seasonality engine.

    No Telegram-specific history is created here.  The exact completed
    monthly-return master used by the Seasonality workspace remains the one
    source of truth; only the presentation filters live per Telegram member.
    """
    workspace = get_seasonality_workspace(
        month=int(filters["month"]),
        direction=str(filters["direction"]),
        min_years=int(filters["min_years"]),
        min_win_rate=float(filters["min_win_rate"]),
        min_average_return=float(filters["min_average_return"]),
        limit=250,
    )
    matches = list(workspace.get("matches") or [])
    filtered: list[dict] = []
    for candidate in matches:
        delivery = candidate.get("delivery") or {}
        obv = delivery.get("obv") or {}
        gcd = candidate.get("gcd") or {}
        fno = candidate.get("fno") or {}
        if filters["liquidity"] == "TRADEABLE" and not _seasonality_tradable(candidate):
            continue
        if filters["fno"] == "ONLY" and not bool(fno.get("eligible")):
            continue
        if filters["delivery"] != "ALL" and str(delivery.get("baseline_trend") or "").upper() != filters["delivery"]:
            continue
        if filters["obv"] != "ALL" and str(obv.get("trend") or "").upper() != filters["obv"]:
            continue
        if filters["gcd"] != "ALL" and str(gcd.get("state") or "").upper() != filters["gcd"]:
            continue
        filtered.append(candidate)
    return filtered, workspace


def _seasonality_filter_label(filters: dict) -> str:
    direction = "Bullish" if filters["direction"] == "positive" else "Bearish"
    edge = f"≥{filters['min_average_return']}%" if filters["direction"] == "positive" else f"≤−{filters['min_average_return']}%"
    rate = f"Win {filters['min_win_rate']}%+" if filters["direction"] == "positive" else f"Loss {filters['min_win_rate']}%+"
    return " · ".join([
        direction,
        f"{filters['min_years']}Y+",
        rate,
        f"Edge {edge}",
        "Tradeable" if filters["liquidity"] == "TRADEABLE" else "All liquidity",
        "F&O only" if filters["fno"] == "ONLY" else "Cash + F&O",
    ])


def _seasonality_current_check(candidate: dict) -> str:
    delivery = candidate.get("delivery") or {}
    obv = delivery.get("obv") or {}
    delivery_trend = str(delivery.get("baseline_trend") or "").upper()
    obv_trend = str(obv.get("trend") or "").upper()
    if delivery_trend == "RISING" and obv_trend == "RISING":
        return "🟢 Supporting"
    if delivery_trend == "FALLING" and obv_trend == "FALLING":
        return "🔴 Weak flow — history only"
    return "🟡 Mixed — watch closely"


def _seasonality_result_line(candidate: dict, direction: str) -> str:
    delivery = candidate.get("delivery") or {}
    obv = delivery.get("obv") or {}
    gcd = candidate.get("gcd") or {}
    price = candidate.get("price") or {}
    average = float(candidate.get("avg_return") or 0)
    directed = average if direction == "positive" else -average
    edge_icon = "🟢" if directed >= 0 else "🔴"
    frequency = float(candidate.get("win_rate") or 0)
    seasonal_metric = f"{frequency:.0f}% win" if direction == "positive" else f"{100 - frequency:.0f}% loss"
    if gcd.get("status") == "READY":
        state = str(gcd.get("state") or "").replace("_", " ").title() or "Cycle"
        days = gcd.get("days_to_window")
        gcd_label = f"GCD: {state}" + (" now" if state == "Active" and days in {0, None} else f" · {days}D away" if days is not None else "")
    else:
        gcd_label = "GCD: No current window"
    return "\n".join([
        f"• {candidate.get('symbol') or 'SYMBOL'} · {_price(price.get('close'))}",
        f"  {edge_icon} {average:+.2f}% avg · {seasonal_metric} · {candidate.get('years') or 0}Y",
        f"  Flow: {_signal_icon(delivery.get('baseline_trend'))} Delivery / {_signal_icon(obv.get('trend'))} OBV · {gcd_label}",
        f"  Current check: {_seasonality_current_check(candidate)}",
    ])


def _seasonality_result_lines(candidates: list[dict], direction: str) -> list[str]:
    """Keep themes visible without making a filtered Telegram result dense."""
    grouped: dict[str, list[dict]] = {}
    for candidate in candidates:
        grouped.setdefault(str(candidate.get("sector") or "Other"), []).append(candidate)
    lines: list[str] = []
    for sector, sector_candidates in grouped.items():
        if len(sector_candidates) > 1 and sector != "Other":
            lines.extend([f"📌 {sector} · {len(sector_candidates)} stocks", ""])
        lines.extend(_seasonality_result_line(candidate, direction) for candidate in sector_candidates)
        lines.append("")
    return lines[:-1] if lines and not lines[-1] else lines


def _seasonality_home_markup() -> dict:
    return {
        "inline_keyboard": [
            [{"text": "🔎 Check one stock", "callback_data": "sea:quick"}],
            [{"text": "📅 Monthly shortlist", "callback_data": "sea:planner"}],
        ]
    }


def _seasonality_home_message() -> str:
    return "\n".join([
        "📈 TradON • Seasonality",
        "",
        "Choose what you want to review:",
        "",
        "🔎 One stock — type a symbol directly, for example RELIANCE.",
        "📅 Monthly shortlist — a simple next-month Bullish or Bearish F&O review list.",
        "Keep sending stock symbols until /exit.",
        "",
        "All results use completed local history only.",
    ])


def _seasonality_planner_markup(filters: dict) -> dict:
    bullish = "✓ 📈 Bullish shortlist" if filters["direction"] == "positive" else "📈 Bullish shortlist"
    bearish = "✓ 📉 Bearish F&O" if filters["direction"] == "negative" else "📉 Bearish F&O"
    return {
        "inline_keyboard": [
            [{"text": bullish, "callback_data": "sea:bull"}, {"text": bearish, "callback_data": "sea:bearfno"}],
            [{"text": "Show shortlist", "callback_data": "sea:show"}],
            [{"text": "‹ Home", "callback_data": "sea:home"}],
        ]
    }


def _seasonality_planner_message(filters: dict) -> str:
    direction = "Bullish shortlist" if filters["direction"] == "positive" else "Bearish F&O shortlist"
    return "\n".join([
        "📅 TradON • Monthly Seasonality Planner",
        "",
        f"Month: {MONTH_NAMES[int(filters['month']) - 1]}",
        f"View: {direction}",
        "",
        "The plan is ready for the next calendar month. Choose a view, then tap Show shortlist.",
        "The shortlist is research only — review the live chart before any decision.",
    ])


def _seasonality_advanced_markup(filters: dict) -> dict:
    month = MONTH_NAMES[int(filters["month"]) - 1]
    direction = "📈 Bullish" if filters["direction"] == "positive" else "📉 Bearish"
    rate = f"Win {filters['min_win_rate']}%+" if filters["direction"] == "positive" else f"Loss {filters['min_win_rate']}%+"
    edge = f"≥{filters['min_average_return']}%" if filters["direction"] == "positive" else f"≤−{filters['min_average_return']}%"
    return {
        "inline_keyboard": [
            [{"text": "‹ Month", "callback_data": "sea:m-"}, {"text": month, "callback_data": "sea:noop"}, {"text": "Month ›", "callback_data": "sea:m+"}],
            [{"text": f"✓ {direction}" if filters["direction"] == "positive" else direction, "callback_data": "sea:bull"}, {"text": "✓ 📉 Bearish F&O" if filters["direction"] == "negative" and filters["fno"] == "ONLY" else "📉 Bearish F&O", "callback_data": "sea:bearfno"}],
            [{"text": f"History {filters['min_years']}Y+", "callback_data": "sea:yr"}, {"text": rate, "callback_data": "sea:win"}, {"text": f"Edge {edge}", "callback_data": "sea:ret"}],
            [{"text": f"Liquidity: {'Tradeable' if filters['liquidity'] == 'TRADEABLE' else 'All'}", "callback_data": "sea:liq"}, {"text": f"F&O: {'Only' if filters['fno'] == 'ONLY' else 'All'}", "callback_data": "sea:fno"}],
            [{"text": f"Delivery: {filters['delivery'].title()}", "callback_data": "sea:del"}, {"text": f"OBV: {filters['obv'].title()}", "callback_data": "sea:obv"}, {"text": f"GCD: {filters['gcd'].title()}", "callback_data": "sea:gcd"}],
            [{"text": "Show results", "callback_data": "sea:show"}, {"text": "Reset", "callback_data": "sea:reset"}],
            [{"text": "‹ Simple planner", "callback_data": "sea:planner"}, {"text": "Home", "callback_data": "sea:home"}],
        ]
    }


def _seasonality_advanced_message(filters: dict, *, notice: str | None = None) -> str:
    direction_note = "Bearish uses only F&O by default." if filters["direction"] == "negative" else "Bullish includes cash and F&O unless you narrow it."
    lines = [
        "⚙️ TradON • Advanced Seasonality Filters",
        "",
        f"Month: {MONTH_NAMES[int(filters['month']) - 1]}",
        _seasonality_filter_label(filters),
        "",
        direction_note,
        "Tap filters, then choose Show results. Results stay in Telegram and use completed local history only.",
    ]
    if notice:
        lines.extend(["", notice])
    return "\n".join(lines)


def _seasonality_menu_markup(filters: dict) -> dict:
    view = str(filters.get("view") or "HOME").upper()
    if view == "PLANNER":
        return _seasonality_planner_markup(filters)
    return _seasonality_home_markup()


def _seasonality_menu_message(filters: dict, *, notice: str | None = None) -> str:
    view = str(filters.get("view") or "HOME").upper()
    if view == "PLANNER":
        return _seasonality_planner_message(filters)
    if notice:
        return f"{_seasonality_home_message()}\n\n{notice}"
    return _seasonality_home_message()


def _seasonality_results_markup(filters: dict, total: int) -> dict:
    page = int(filters.get("page") or 0)
    buttons: list[list[dict]] = []
    navigation: list[dict] = []
    if page > 0:
        navigation.append({"text": "‹ Previous", "callback_data": "sea:prev"})
    if (page + 1) * _SEASONALITY_PAGE_SIZE < total:
        navigation.append({"text": "Next ›", "callback_data": "sea:next"})
    if navigation:
        buttons.append(navigation)
    buttons.append([{"text": "Change shortlist", "callback_data": "sea:planner"}])
    buttons.append([{"text": "Home", "callback_data": "sea:home"}])
    return {"inline_keyboard": buttons}


def _seasonality_results_message(filters: dict) -> tuple[str, dict]:
    matches, workspace = _seasonality_matches(filters)
    total = len(matches)
    page = int(filters.get("page") or 0)
    max_page = max(0, (total - 1) // _SEASONALITY_PAGE_SIZE)
    if page > max_page:
        filters["page"] = max_page
        page = max_page
    start = page * _SEASONALITY_PAGE_SIZE
    selected = matches[start:start + _SEASONALITY_PAGE_SIZE]
    lines = [
        f"{'📈' if filters['direction'] == 'positive' else '📉'} TradON • {MONTH_NAMES[int(filters['month']) - 1]} Seasonality Results",
        "",
        _seasonality_filter_label(filters),
        f"Showing {start + 1 if total else 0}–{min(start + _SEASONALITY_PAGE_SIZE, total)} of {total} matches",
        "",
    ]
    if selected:
        lines.extend(_seasonality_result_lines(selected, str(filters["direction"])))
    else:
        lines.append("No stored seasonal match passes this filter combination. Adjust filters to broaden the review list.")
    history = (workspace.get("coverage") or {}).get("history_through")
    lines.extend([
        "",
        f"Data through: {_date(history)}",
        "Research only — Seasonality is historical context, not an automatic trade call.",
    ])
    return "\n".join(lines), _seasonality_results_markup(filters, total)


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
        "TradON • GCD",
        "",
        str(candidate.get("symbol") or "SYMBOL"),
        f"Last confirmed close: {_price(daily.get('close'))}",
        f"Data through: {_date(data_as_of)}",
        "",
        f"GCD cycle: {_signal_icon(cycle.get('state'))} {cycle_state}",
        f"Start date: {_date(cycle.get('anchor_date'))}",
        f"Review window: {cycle.get('window_sessions') or 15} trading sessions",
        f"Cycle evidence: {cycle.get('sample_years') or 0} years · {float(cycle.get('win_rate_pct') or 0):.0f}% win",
        f"Held-out validation: {_signal_icon(validation.get('status'))} {_readable(validation.get('status'))}",
        f"Market regime: {_signal_icon(regime.get('overall'))} {_readable(regime.get('overall'))}",
        f"Seasonality: {_signal_icon((candidate.get('seasonality') or {}).get('status'))} {_readable((candidate.get('seasonality') or {}).get('status'))}",
        f"Daily / Weekly: {_signal_icon(daily.get('cycle_alignment'))} {_readable(daily.get('cycle_alignment'))} / {_signal_icon(weekly.get('cycle_alignment'))} {_readable(weekly.get('cycle_alignment'))}",
        "",
        f"Pre-cycle delivery: {_pre_cycle_delivery_text(pre_cycle)}",
        f"Current delivery: {_signal_icon(delivery.get('trend'))} {_current_delivery_text(delivery)}",
        f"Volume: {volume.get('vs_own_20d') if volume.get('vs_own_20d') is not None else '—'}× own 20D · OBV: {_signal_icon(obv.get('trend'))} {_readable(obv.get('trend'))}",
        f"Status: {_signal_icon(candidate.get('stage'))} {_readable(candidate.get('stage'))}",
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
        "TradON • GCD Research",
        "",
        str(candidate.get("symbol") or "SYMBOL"),
        f"Last confirmed close: {_price(daily.get('close'))}",
        f"Data through: {_date(data_as_of)}",
        f"▸ VERDICT: {_research_verdict(candidate)}",
        "",
        "Cycle",
        f"• State: {cycle_state}",
        f"• Start date: {_date(cycle.get('anchor_date'))}",
        f"• Review window: {cycle.get('window_sessions') or 15} trading sessions",
        _returns_summary(cycle),
        f"• Held-out validation: {_signal_icon(validation.get('status'))} {_readable(validation.get('status'))} · {validation.get('test_years') if validation.get('test_years') is not None else '—'} year(s) · {validation.get('test_win_rate_pct') if validation.get('test_win_rate_pct') is not None else '—'}% win",
        f"• Historical range: {_readable(risk.get('status'))} · median / worst adverse {risk.get('median_adverse_pct') if risk.get('median_adverse_pct') is not None else '—'}% / {risk.get('worst_adverse_pct') if risk.get('worst_adverse_pct') is not None else '—'}%",
        "",
        "Confirmation",
        f"• Seasonality: {_signal_icon((candidate.get('seasonality') or {}).get('status'))} {_readable((candidate.get('seasonality') or {}).get('status'))}",
        f"• Daily / Weekly: {_signal_icon(daily.get('cycle_alignment'))} {_readable(daily.get('cycle_alignment'))} / {_signal_icon(weekly.get('cycle_alignment'))} {_readable(weekly.get('cycle_alignment'))}",
        f"• Daily RSI / Weekly RSI: {daily.get('rsi14') if daily.get('rsi14') is not None else '—'} / {weekly.get('rsi14') if weekly.get('rsi14') is not None else '—'}",
        f"• Market / Sector regime: {_readable((regime.get('market') or {}).get('status'))} / {_readable((regime.get('sector') or {}).get('status'))}",
        "",
        "Participation before cycle",
        f"• Pre-cycle delivery: {_pre_cycle_delivery_text(pre_cycle)}",
        f"• 5D / 15D / 20D delivery: {pre_cycle.get('avg_5d_pct') if pre_cycle.get('avg_5d_pct') is not None else '—'}% / {pre_cycle.get('avg_15d_pct') if pre_cycle.get('avg_15d_pct') is not None else '—'}% / {pre_cycle.get('avg_20d_pct') if pre_cycle.get('avg_20d_pct') is not None else '—'}%",
        f"• 5D / 15D versus own 20D: {pre_cycle.get('five_vs_20d') if pre_cycle.get('five_vs_20d') is not None else '—'}× / {pre_cycle.get('fifteen_vs_20d') if pre_cycle.get('fifteen_vs_20d') is not None else '—'}×",
        f"• Current delivery: {_signal_icon(delivery.get('trend'))} {_current_delivery_text(delivery)}",
        f"• Volume / OBV: {volume.get('vs_own_20d') if volume.get('vs_own_20d') is not None else '—'}× own 20D / {_signal_icon(obv.get('trend'))} {_readable(obv.get('trend'))}",
        f"• Price reaction: {_signal_icon(reaction.get('label'))} {_readable(reaction.get('label'))}",
        "",
        f"Research status: {_readable(candidate.get('stage'))}",
        "Research only — review the live chart before any decision.",
    ])


def _cycle_history_reply(candidate: dict, data_as_of: str) -> str:
    cycle = candidate.get("cycle") or {}
    return "\n".join([
        "TradON • GCD Cycle History",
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
    technical = candidate.get("technical") or {}
    daily = technical.get("daily") or {}
    cycle = candidate.get("cycle") or {}
    months = (candidate.get("seasonality") or {}).get("months") or []
    month_label = " / ".join(str(item.get("month_name")) for item in months if isinstance(item, dict) and item.get("month_name")) or "Seasonality"
    context_label = str(candidate.get("sector") or f"GCD {str(cycle.get('direction') or 'cycle').title()}")
    return "\n".join([
        "📈 TradON • SEASONALITY CHECK",
        "",
        f"{candidate.get('symbol') or 'SYMBOL'} — {month_label}",
        f"{_price(daily.get('close'))} · {context_label} · As on {_date(data_as_of)}",
        "",
        _seasonality_summary(candidate),
        "",
        "Research only — review the live chart before any decision.",
    ])


def _legacy_seasonality_stock_reply(db: Session, symbol: str, *, detail: bool = False) -> tuple[str, dict | None]:
    """Build the fast one-stock Seasonality view from canonical local data.

    This intentionally reads one symbol's completed monthly history and its
    locally stored daily candles. It never starts a scanner or downloads data,
    so a family member gets an immediate, self-contained answer.
    """
    rows = list(db.scalars(select(Price).where(Price.symbol == symbol).order_by(Price.date.desc()).limit(45)).all())
    months = [row for row in get_stock_seasonality(symbol) if isinstance(row, dict)]
    if not rows or not months:
        suggestions = suggest_symbols(symbol, list(db.scalars(select(Price.symbol).distinct().order_by(Price.symbol)).all()))
        hint = f" Try: {', '.join(suggestions)}." if suggestions else " Try /gcd RELIANCE."
        return f"📈 TradON • Seasonality\n\nNo stored completed Seasonality history found for {symbol}.{hint}", None

    rows.reverse()
    history = pd.DataFrame([
        {
            "DATE": row.date,
            "open": row.open,
            "high": row.high,
            "low": row.low,
            "close": row.close,
            "volume": row.volume,
            "deliv_pct": row.deliv_pct, "deliv_qty": row.deliv_qty, "series": row.series,
        }
        for row in rows
    ])
    flow = build_delivery_snapshot(history)
    latest = rows[-1]
    # The stock reply is deliberately anchored to the last stored price, not
    # the device clock.  This makes "current" and "next" month honest even
    # when the market is closed or a local refresh is temporarily behind.
    current_month = int(latest.date.month)
    next_month = 1 if current_month == 12 else current_month + 1
    current = next((row for row in months if int(row.get("month") or 0) == current_month), None)
    next_window = next((row for row in months if int(row.get("month") or 0) == next_month), None)
    # A newly listed symbol can have incomplete monthly coverage.  Keep the
    # reply visible and say so rather than silently swapping in a different
    # month and creating a misleading "current" result.
    current = current or {"month": current_month, "month_name": MONTH_NAMES[current_month - 1], "avg_return": None, "win_rate": None, "years": 0, "median_return": None}
    next_window = next_window or {"month": next_month, "month_name": MONTH_NAMES[next_month - 1], "avg_return": None, "win_rate": None, "years": 0, "median_return": None}
    strongest = max(months, key=lambda item: float(item.get("avg_return") or float("-inf")))
    weakest = min(months, key=lambda item: float(item.get("avg_return") or float("inf")))
    current_average = current.get("avg_return")
    current_win_rate = current.get("win_rate")
    baseline = str(flow.get("baseline_trend") or "UNAVAILABLE")
    obv = str((flow.get("obv") or {}).get("trend") or "UNAVAILABLE")
    volume = flow.get("volume") or {}
    observation = str((flow.get("participation") or {}).get("observation") or "UNAVAILABLE")
    candidate, radar = _saved_candidate(db, symbol)
    cycle = (candidate or {}).get("cycle") or {}
    cycle_label = "No current GCD window"
    if radar.get("status") == "READY" and cycle:
        state = _readable(cycle.get("state"))
        days = cycle.get("days_to_window")
        cycle_label = f"{state}" + (" now" if days in {0, None} and str(cycle.get("state") or "").upper() == "ACTIVE" else f" · {days}D" if days is not None else "")

    if current_average is None:
        verdict = "⚪ Current-month history is not sufficient"
        next_step = "Use the stored history as a watch-only reference until more completed months are available."
    elif current_average > 0 and float(current_win_rate or 0) >= 70:
        verdict = "🟢 Current-month seasonal edge is strong"
        next_step = "Historical context is constructive; confirm the live chart before any decision."
    elif current_average > 0:
        verdict = "🟡 Current-month history needs confirmation"
        next_step = "Keep on watch; current flow and the live chart need confirmation."
    else:
        verdict = "🔴 Current-month seasonal history is weak"
        next_step = "Keep it as a watch-only read; the current flow does not replace the historical context."

    current_name = str(current.get("month_name") or MONTH_NAMES[current_month - 1])
    next_name = str(next_window.get("month_name") or MONTH_NAMES[next_month - 1])
    def month_edge(item: dict) -> str:
        average = item.get("avg_return")
        win_rate = item.get("win_rate")
        years = int(item.get("years") or 0)
        if average is None or win_rate is None or not years:
            return "⚪ History building"
        icon = "🟢" if float(average) > 0 else "🔴" if float(average) < 0 else "🟡"
        return f"{icon} {float(average):+.2f}% avg · {float(win_rate):.0f}% win · {years}Y"
    markup = {
        "inline_keyboard": [[
            {"text": "TAOS detail" if not detail else "Quick snapshot", "callback_data": f"seastock:{symbol}:{'detail' if not detail else 'quick'}"},
            {"text": "Monthly planner", "callback_data": "sea:planner"},
        ]]
    }
    if not detail:
        return "\n".join([
            "📅 TradON • SEASONALITY CHECK",
            "",
            symbol,
            f"{_price(latest.close)} · Data: {_date(latest.date)}",
            "",
            verdict,
            "",
            f"🗓️ CURRENT · {current_name}",
            month_edge(current),
            f"➡️ NEXT · {next_name}",
            month_edge(next_window),
            "",
            f"Current flow: {_signal_icon(baseline)} Delivery / {_signal_icon(obv)} OBV",
            f"GCD timing: {_signal_icon(cycle.get('state'))} {cycle_label}",
            "",
            f"💡 {next_step}",
            "Research only — historical context, not an automatic trade call.",
        ]), markup

    return "\n".join([
        "📈 TradON • SEASONALITY CHECK",
        "",
        f"{symbol} — Current {current_name} / Next {next_name}",
        f"{_price(latest.close)} · As on {_date(latest.date)}",
        "",
        "▸ VERDICT",
        verdict,
        f"💡 {next_step}",
        "",
        "▸ INSTITUTIONAL FLOW",
        f"Delivery: {_signal_icon(baseline)} {_readable(baseline)} · {flow.get('today_pct') if flow.get('today_pct') is not None else '—'}% today / {flow.get('avg_20d_pct') if flow.get('avg_20d_pct') is not None else '—'}% 20D",
        f"Volume: {_signal_icon(volume.get('label'))} {volume.get('vs_own_20d') if volume.get('vs_own_20d') is not None else '—'}× own 20D · OBV {_signal_icon(obv)} {_readable(obv)}",
        f"Participation: {_signal_icon(observation)} {_readable(observation)}",
        "",
        "▸ SEASONALITY",
        f"Current · {current_name}: {month_edge(current)} · median {float(current.get('median_return') or 0):+.2f}%",
        f"Next · {next_name}: {month_edge(next_window)} · median {float(next_window.get('median_return') or 0):+.2f}%",
        f"Best / weak month: {strongest.get('month_name') or '—'} {float(strongest.get('avg_return') or 0):+.2f}% / {weakest.get('month_name') or '—'} {float(weakest.get('avg_return') or 0):+.2f}%",
        f"GCD timing: {_signal_icon(cycle.get('state'))} {cycle_label}",
        "",
        "Research only — review the live chart before any decision.",
    ]), markup


def _seasonality_confidence(item: dict) -> tuple[str, str]:
    """Return an honest, small-sample-aware label for one calendar month.

    Average return on its own is not enough: a positive average with a
    negative median or a low win rate is a mixed historical record, not a
    green signal.  Keeping this rule in one place makes the individual
    Telegram read internally consistent with the monthly planner.
    """
    years = int(item.get("years") or 0)
    average = item.get("avg_return")
    median = item.get("median_return")
    win_rate = item.get("win_rate")
    if average is None or median is None or win_rate is None or years < 3:
        return "⚪", "History building"
    if float(average) < 0:
        return "🔴", "Weak"
    if float(average) > 0 and float(median) > 0 and float(win_rate) >= 60:
        return "🟢", "Strong"
    return "🟡", "Mixed"


def _seasonality_edge_line(item: dict) -> str:
    """A compact month row that does not conceal risk or sample size."""
    average = item.get("avg_return")
    win_rate = item.get("win_rate")
    years = int(item.get("years") or 0)
    if average is None or win_rate is None or not years:
        return "⚪ History building"
    icon, confidence = _seasonality_confidence(item)
    return (
        f"{icon} {confidence} · {float(average):+.2f}% avg · {float(item.get('median_return') or 0):+.2f}% median\n"
        f"{float(win_rate):.0f}% win · {years}Y · worst {float(item.get('worst_return') or 0):+.2f}%"
    )


def _seasonality_stock_reply(db: Session, symbol: str, *, detail: bool = False) -> tuple[str, None]:
    """Plain, complete Seasonality read for one locally stored stock.

    The reply deliberately has no inline buttons.  It is the same compact
    three-month view in a personal chat or a member-only family-group reply;
    ``detail`` simply adds recent-history and best/worst context.
    """
    rows = list(db.scalars(select(Price).where(Price.symbol == symbol).order_by(Price.date.desc()).limit(45)).all())
    months = [row for row in get_stock_seasonality(symbol) if isinstance(row, dict)]
    if not rows or not months:
        suggestions = suggest_symbols(symbol, list(db.scalars(select(Price.symbol).distinct().order_by(Price.symbol)).all()))
        hint = f" Try: {', '.join(suggestions)}." if suggestions else " Try /seasonality RELIANCE."
        return f"📈 TradON • Seasonality\n\nNo completed local Seasonality history was found for {symbol}.{hint}", None

    rows.reverse()
    history = pd.DataFrame([
        {
            "DATE": row.date, "open": row.open, "high": row.high, "low": row.low,
            "close": row.close, "volume": row.volume, "deliv_pct": row.deliv_pct, "deliv_qty": row.deliv_qty, "series": row.series,
        }
        for row in rows
    ])
    flow = build_delivery_snapshot(history)
    latest = rows[-1]
    current_month = int(latest.date.month)
    requested_months = [((current_month - 1 + offset) % 12) + 1 for offset in range(3)]
    by_month = {int(item.get("month") or 0): item for item in months}
    month_rows = [by_month.get(month, {"month": month, "month_name": MONTH_NAMES[month - 1]}) for month in requested_months]
    current, next_month, next_two_month = month_rows
    average = current.get("avg_return")
    _, current_confidence = _seasonality_confidence(current)
    if current_confidence == "History building":
        verdict = "⚪ Current-month history is still building."
    elif current_confidence == "Strong":
        verdict = "🟢 Current-month history is strong; live price and flow still need review."
    elif current_confidence == "Mixed":
        verdict = "🟡 Current-month history is positive, but the edge needs live confirmation."
    else:
        verdict = "🔴 Current-month history is weak; this is a caution reference, not a trade call."

    future_positive = sum(
        1 for item in (next_month, next_two_month)
        if item.get("avg_return") is not None and float(item["avg_return"]) > 0
    )
    baseline = str(flow.get("baseline_trend") or "UNAVAILABLE")
    obv = str((flow.get("obv") or {}).get("trend") or "UNAVAILABLE")
    candidate, radar = _saved_candidate(db, symbol)
    cycle = (candidate or {}).get("cycle") or {}
    if radar.get("status") == "READY" and cycle:
        state = _readable(cycle.get("state"))
        days = cycle.get("days_to_window")
        gcd_line = f"{_signal_icon(cycle.get('state'))} {state}" + (" now" if days in {0, None} else f" · {days}D")
    else:
        gcd_line = "⚪ No fresh GCD timing context"

    lines = [
        "📈 TradON • Seasonality",
        "",
        f"{symbol} · {_price(latest.close)}",
        f"📆 Data as of: {_date(latest.date)}",
        "",
        "▸ VERDICT",
        verdict,
        "",
        f"🗓️ CURRENT · {current.get('month_name') or MONTH_NAMES[current_month - 1]}",
        _seasonality_edge_line(current),
        "",
        f"➡️ NEXT · {next_month.get('month_name')}",
        _seasonality_edge_line(next_month),
        "",
        f"➡️ NEXT +2 · {next_two_month.get('month_name')}",
        _seasonality_edge_line(next_two_month),
        f"3-month continuity: {future_positive}/2 next months have a positive historical average.",
        "",
        "▸ CURRENT FLOW & TIMING",
        f"Delivery / OBV: {_signal_icon(baseline)} {_readable(baseline)} / {_signal_icon(obv)} {_readable(obv)}",
        f"GCD: {gcd_line}",
    ]
    if detail:
        strongest = max(months, key=lambda item: float(item.get("avg_return") or float("-inf")))
        weakest = min(months, key=lambda item: float(item.get("avg_return") or float("inf")))
        lines.extend([
            "",
            "▸ EXTRA HISTORY",
            f"Current recent 3Y / 5Y: {float(current.get('recent_3y') or 0):+.2f}% / {float(current.get('recent_5y') or 0):+.2f}%",
            f"Best / weak month: {strongest.get('month_name')} {float(strongest.get('avg_return') or 0):+.2f}% / {weakest.get('month_name')} {float(weakest.get('avg_return') or 0):+.2f}%",
        ])
    lines.extend([
        "",
        "Research only — completed local history, not an automatic trade call.",
    ])
    return "\n".join(lines), None


def _planner_flow(candidate: dict) -> str:
    delivery = candidate.get("delivery") or {}
    obv = delivery.get("obv") or {}
    gcd = candidate.get("gcd") or {}
    state = str(gcd.get("state") or "").replace("_", " ").title()
    days = gcd.get("days_to_window")
    gcd_text = "No cycle" if not state else f"{state}" + (f" {days}D" if days not in {None, 0} else "")
    return f"Flow {_signal_icon(delivery.get('baseline_trend'))}D / {_signal_icon(obv.get('trend'))}O · GCD {gcd_text}"


_PLANNER_SCOPES = {"LIQUID", "ALL", "SECONDARY", "LOWLIQ", "BEARISH", "FOCUS"}
_PLANNER_SCOPE_LABELS = {
    "LIQUID": "Liquid working list",
    "FOCUS": "Final Focus shortlist",
    "ALL": "Full seasonal universe",
    "SECONDARY": "Secondary-liquidity review",
    "LOWLIQ": "Low-liquidity reference",
    "BEARISH": "Bearish F&O watch",
}


def _planner_liquidity_tier(item: dict) -> str:
    """Classify display liquidity without changing stored seasonality data."""
    price = item.get("price") or {}
    liquidity = ((item.get("delivery") or {}).get("liquidity") or {})
    try:
        close = float(price.get("close") or 0)
        turnover = float(liquidity.get("avg_turnover_20d") or 0)
    except (TypeError, ValueError):
        return "LOWLIQ"
    if close >= 20 and turnover >= 10_000_000:  # ₹1Cr average daily turnover
        return "LIQUID"
    if close >= 20 and turnover >= 5_000_000:  # ₹50L–₹1Cr review bucket
        return "SECONDARY"
    return "LOWLIQ"


def _planner_priority_key(item: dict) -> tuple[float, float, float, str]:
    win_rate = float(item.get("win_rate") or 0)
    confidence_rank = 3 if win_rate >= 80 else 2 if win_rate >= 70 else 1 if win_rate >= 60 else 0
    return (-confidence_rank, -float(item.get("avg_return") or 0), -win_rate, str(item.get("symbol") or ""))


def _seasonality_focus_gaps(item: dict) -> list[str]:
    """Explain why a strong seasonal stock belongs in Prepare, not Now."""
    delivery = item.get("delivery") or {}
    obv = delivery.get("obv") or {}
    gcd = item.get("gcd") or {}
    gaps: list[str] = []
    if str(delivery.get("baseline_trend") or "").upper() not in {"RISING", "STABLE"}:
        gaps.append("Delivery")
    if str(obv.get("trend") or "").upper() != "RISING":
        gaps.append("OBV")
    state = str(gcd.get("state") or "").upper()
    days = gcd.get("days_to_window")
    try:
        timely = state == "ACTIVE" or (state == "UPCOMING" and 0 <= int(days) <= 14)
    except (TypeError, ValueError):
        timely = state == "ACTIVE"
    if not timely:
        gaps.append("GCD timing")
    return gaps


def _is_seasonality_focus_core(item: dict) -> bool:
    """The user-approved high-conviction seasonal and liquidity gate."""
    try:
        return (
            int(item.get("years") or 0) >= 5
            and float(item.get("win_rate") or 0) >= 70
            and float(item.get("avg_return") or 0) >= 5
            and float(item.get("median_return") or 0) > 0
            and str(item.get("planner_liquidity") or "") == "LIQUID"
        )
    except (TypeError, ValueError):
        return False


def _planner_messages(*, target_month: int | None = None, scope: str = "LIQUID") -> list[str]:
    """Create the approved compact, liquidity-aware monthly planner.

    The default is deliberately a manageable **working list**, not a hidden
    filter: all universe, lower-liquidity, secondary and bearish F&O views
    remain explicitly available through plain Telegram commands.
    """
    scope = str(scope or "LIQUID").upper()
    if scope == 'ALL':
        from app.services.telegram_research_workflow import monthly_messages
        from app.services.market_data_freshness import market_source_freshness
        raw_date = market_source_freshness().get('latest_price_date')
        if not raw_date:
            return ['TradON • Seasonality Planner\nData as of: unavailable\nVerified price data is pending.']
        today = datetime.now().date()
        next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
        target = next_month.replace(month=target_month) if target_month else next_month
        return monthly_messages(target, date.fromisoformat(raw_date))
    if scope not in _PLANNER_SCOPES:
        scope = "LIQUID"
    planned_month = target_month or ((date.today().month % 12) + 1)
    workspace = get_monthly_seasonality_universe(planned_month, min_years=1)
    candidates = list(workspace.get("matches") or [])
    for item in candidates:
        item["planner_liquidity"] = _planner_liquidity_tier(item)
    evidence_ready = [item for item in candidates if int(item.get("years") or 0) >= 3]
    history_building = [item for item in candidates if item not in evidence_ready]
    positive = [item for item in evidence_ready if float(item.get("avg_return") or 0) > 0]
    tier_80 = [item for item in positive if float(item.get("win_rate") or 0) >= 80]
    tier_70 = [item for item in positive if 70 <= float(item.get("win_rate") or 0) < 80]
    tier_60 = [item for item in positive if 60 <= float(item.get("win_rate") or 0) < 70]
    reference = [item for item in evidence_ready if item not in tier_80 + tier_70 + tier_60]
    bearish_fno = [
        item for item in candidates
        if bool((item.get("fno") or {}).get("eligible"))
        and float(item.get("avg_return") or 0) < 0
        and float(item.get("win_rate") or 0) <= 40
    ]
    focus_core = [item for item in candidates if _is_seasonality_focus_core(item)]
    focus_now = [item for item in focus_core if not _seasonality_focus_gaps(item)]
    focus_prepare = [item for item in focus_core if item not in focus_now]

    if scope == "ALL":
        scoped = candidates
    elif scope == "FOCUS":
        scoped = focus_now + focus_prepare
    elif scope == "SECONDARY":
        scoped = [item for item in positive if item["planner_liquidity"] == "SECONDARY"]
    elif scope == "LOWLIQ":
        scoped = [item for item in positive if item["planner_liquidity"] == "LOWLIQ"]
    elif scope == "BEARISH":
        scoped = bearish_fno
    else:
        scoped = [item for item in positive if item["planner_liquidity"] == "LIQUID"]

    # A planner is a daily working queue, not a dump of hundreds of rows.
    # The full/special-purpose plain commands expose every retained row.
    ordered_scoped = sorted(scoped, key=_planner_priority_key)
    display_limit = 30 if scope == "LIQUID" else None
    displayed = ordered_scoped[:display_limit] if display_limit else ordered_scoped
    displayed_symbols = {str(item.get("symbol") or "") for item in displayed}
    displayed_ready = [item for item in evidence_ready if str(item.get("symbol") or "") in displayed_symbols]
    displayed_history_building = [item for item in history_building if str(item.get("symbol") or "") in displayed_symbols]
    displayed_positive = [item for item in displayed_ready if float(item.get("avg_return") or 0) > 0]
    displayed_80 = [item for item in displayed_positive if float(item.get("win_rate") or 0) >= 80]
    displayed_70 = [item for item in displayed_positive if 70 <= float(item.get("win_rate") or 0) < 80]
    displayed_60 = [item for item in displayed_positive if 60 <= float(item.get("win_rate") or 0) < 70]
    displayed_reference = [item for item in displayed_ready if item not in displayed_80 + displayed_70 + displayed_60]

    history = _date(workspace.get("history_through"))
    overview = "\n".join([
        f"📅 TradON • {workspace.get('month_name')} Seasonality Planner",
        "",
        f"View: {_PLANNER_SCOPE_LABELS[scope]}",
        "",
        "UNIVERSE COUNTS",
        f"🟢 80%+ positive: {len(tier_80)}",
        f"🟡 70–79% positive: {len(tier_70)}",
        f"⚪ 60–69% positive: {len(tier_60)}",
        f"📚 Reference / lower edge: {len(reference)}",
        f"🆕 History building (1–2Y): {len(history_building)}",
        f"🔴 Bearish F&O watch: {len(bearish_fno)}",
        "",
        f"💧 Liquid ₹1Cr+ working stocks: {len([item for item in positive if item['planner_liquidity'] == 'LIQUID'])}",
        f"💧 Secondary ₹50L–₹1Cr: {len([item for item in positive if item['planner_liquidity'] == 'SECONDARY'])}",
        f"💧 Low liquidity / penny reference: {len([item for item in positive if item['planner_liquidity'] == 'LOWLIQ'])}",
        f"⭐ Focus command: {len(focus_now)} now · {len(focus_prepare)} prepare",
        f"Showing: {len(displayed)} of {len(scoped)} in this view.",
        "",
        "Other views: /seasonality plan focus · /seasonality plan all · /seasonality plan secondary · /seasonality plan lowliq · /seasonality plan bearish",
        f"Data through: {history}",
        "Flow and GCD are visible context, never a hidden exclusion rule.",
    ])

    def section(title: str, rows: list[dict], *, focus: bool = False) -> list[str]:
        if not rows:
            return []
        chunks = [rows[index:index + 18] for index in range(0, len(rows), 18)]
        messages: list[str] = []
        for index, chunk in enumerate(chunks, start=1):
            header = title + (f" · Part {index}/{len(chunks)}" if len(chunks) > 1 else "")
            lines = [header, "", "SYMBOL · AVG · WIN · YRS", ""]
            for item in sorted(chunk, key=_planner_priority_key):
                price = (item.get("price") or {}).get("close")
                lines.extend([
                    f"• {item.get('symbol')} · {float(item.get('avg_return') or 0):+.2f}% · {float(item.get('win_rate') or 0):.0f}% · {int(item.get('years') or 0)}Y",
                    f"  {_price(price)} · {_planner_flow(item)}",
                ])
                if focus:
                    gaps = _seasonality_focus_gaps(item)
                    lines.append("  ✅ Seasonal + liquidity + flow + timing" if not gaps else f"  ⏳ Prepare: {', '.join(gaps)}")
            messages.append("\n".join(lines))
        return messages

    if scope == "FOCUS":
        return [overview] + section("⭐ FOCUS NOW · all checks supporting", focus_now, focus=True) + section("📝 FOCUS PREPARE · strong history, one check still pending", focus_prepare, focus=True)
    if scope == "BEARISH":
        return [overview] + section("🔴 BEARISH F&O · historical caution", displayed)
    return [overview] + section("🟢 80%+ WIN · positive history", displayed_80) + section("🟡 70–79% WIN · positive history", displayed_70) + section("⚪ 60–69% WIN · positive history", displayed_60) + section("📚 REFERENCE · mixed or lower seasonal edge", displayed_reference) + section("🆕 HISTORY BUILDING · 1–2 completed years", displayed_history_building)


def _seasonality_mode_message(*, group: bool = False) -> str:
    if group:
        return "\n".join([
            "📈 TradON • Private Seasonality in this group",
            "",
            "Use /seasonality RELIANCE for each check. The command and result stay visible only to you.",
            "For the complete next-month plan, use /seasonality plan.",
            "",
            "No filter buttons. No personal-chat setup needed.",
        ])
    return "\n".join([
        "📈 TradON • Seasonality mode ready",
        "",
        "Now type a stock symbol directly — for example RELIANCE or DEEPINDS.",
        "You will receive Current, Next and Next +2 month history with Delivery, OBV, GCD and one factual verdict.",
        "",
        "Use /seasonality plan focus for the final shortlist, or /seasonality plan for the liquid working list. Use /exit when you are finished.",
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
        "TradON • Private GCD setup",
        "",
        "I received your request. GCD research stays private, so its result is sent only to your personal TradON chat.",
        "",
        "One-time setup:",
        "1. Open TradON in a private chat.",
        "2. Send /gcd once.",
        "3. Return here and use /gcd@jovado_jaimin_bot, then type a symbol.",
        "",
        "After that, I will acknowledge the request here and send the research result privately.",
    ])


def _open_private_seasonality_menu(
    db: Session,
    recipient: TelegramRecipient,
    sender_id: str,
    update_id: int,
    client: TelegramBotClient,
    *,
    category: str,
) -> bool:
    """Open a member's private Seasonality controls without group disclosure."""
    session = _seasonality_session(db, sender_id, recipient)
    filters = _seasonality_filters(session.seasonality_filters)
    session.seasonality_filters = filters
    try:
        client.send_chat_action(recipient.chat_id)
    except TelegramBotError:
        pass
    return _record_reply(
        db,
        recipient,
        update_id,
        category,
        _seasonality_menu_message(filters),
        client,
        markup=_seasonality_menu_markup(filters),
    )


def _open_group_seasonality_menu(
    db: Session,
    group: TelegramRecipient,
    sender_id: str,
    client: TelegramBotClient,
    *,
    supplied_filters: dict | None = None,
) -> None:
    """Open filters in the family group for the requester alone.

    The member never has to start a personal bot chat. Telegram renders this
    response in the same family conversation but hides it from every other
    member, including the filter buttons and the eventual shortlist.
    """
    session = _seasonality_session(db, sender_id, group)
    _set_group_research_mode(db, sender_id, group.chat_id, "SEASONALITY")
    if supplied_filters is not None:
        session.seasonality_filters = _seasonality_filters(supplied_filters)
    filters = _seasonality_filters(session.seasonality_filters)
    session.seasonality_filters = filters
    client.send_ephemeral_message(
        group.chat_id,
        sender_id,
        _seasonality_menu_message(filters),
        reply_markup=_seasonality_menu_markup(filters),
    )


def _update_group_seasonality_menu(
    db: Session,
    group: TelegramRecipient,
    command: dict,
    client: TelegramBotClient,
) -> None:
    """Apply a private family-group filter click without a public trace."""
    session = _seasonality_session(db, command["sender_id"], group)
    action = str(command.get("action") or "")
    if action == "noop":
        return
    if action == "quick":
        message = "🔎 TradON • Seasonality mode ready\n\nNow type one stock symbol directly — for example RELIANCE or DEEPINDS.\n\nKeep checking symbols until /exit."
        markup = {"inline_keyboard": [[{"text": "‹ Home", "callback_data": "sea:home"}]]}
        client.send_ephemeral_message(
            group.chat_id, command["sender_id"], message, reply_markup=markup, callback_query_id=command.get("callback_id"),
        )
        return
    filters, show_results = _update_seasonality_filters(
        _seasonality_filters(session.seasonality_filters), action,
    )
    session.seasonality_filters = filters
    if show_results:
        message, markup = _seasonality_results_message(filters)
    else:
        message, markup = _seasonality_menu_message(filters), _seasonality_menu_markup(filters)
    source_ephemeral_message_id = command.get("source_ephemeral_message_id")
    if source_ephemeral_message_id is not None:
        try:
            client.edit_ephemeral_message(
                group.chat_id,
                command["sender_id"],
                int(source_ephemeral_message_id),
                message,
                reply_markup=markup,
            )
            return
        except (TelegramBotError, TypeError, ValueError) as exc:
            # An ephemeral interaction may expire or be unavailable to a
            # temporarily offline device. In that case send a new private view
            # in the same group; never fall back to a public group message.
            logger.warning("Could not edit member-only Seasonality view; sending a new private view: %s", exc)
    client.send_ephemeral_message(
        group.chat_id,
        command["sender_id"],
        message,
        reply_markup=markup,
        callback_query_id=command.get("callback_id"),
    )


def _deliver_group_seasonality_stock(
    db: Session,
    group: TelegramRecipient,
    command: dict,
    client: TelegramBotClient,
) -> None:
    """Deliver one Seasonality stock view only to its requesting member."""
    message, markup = _seasonality_stock_reply(
        db, command["symbol"], detail=str(command.get("view") or "quick") == "detail",
    )
    source_ephemeral_message_id = command.get("source_ephemeral_message_id")
    if source_ephemeral_message_id is not None:
        try:
            client.edit_ephemeral_message(
                group.chat_id, command["sender_id"], int(source_ephemeral_message_id), message, reply_markup=markup,
            )
            return
        except (TelegramBotError, TypeError, ValueError) as exc:
            logger.warning("Could not edit member-only Seasonality stock view; sending a new private view: %s", exc)
    client.send_ephemeral_message(
        group.chat_id, command["sender_id"], message, reply_markup=markup, callback_query_id=command.get("callback_id"),
    )


def _group_mode_started_message() -> str:
    """Confirm group input without putting GCD research in the group."""
    return "\n".join([
        "TradON • GCD ready",
        "",
        "Type one stock symbol here — for example RELIANCE or DEEPINDS.",
        "TradON will put a private-view button in this group. Only you can open your result.",
        "If Telegram does not pass bare text through, use /gcd RELIANCE directly.",
    ])


def _group_private_result_message(symbol: str) -> str:
    return "\n".join([
        "TradON • Private GCD result ready",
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


def _seasonality_session(db: Session, sender_id: str, recipient: TelegramRecipient) -> TelegramCommandSession:
    """Keep a person's plain-symbol Seasonality mode on their current chat."""
    session = db.get(TelegramCommandSession, sender_id)
    if session is None:
        session = TelegramCommandSession(
            telegram_user_id=sender_id,
            recipient_id=recipient.recipient_id,
            mode="SEASONALITY",
        )
        db.add(session)
    session.recipient_id = recipient.recipient_id
    session.mode = "SEASONALITY"
    db.flush()
    return session


def _clear_mode(db: Session, sender_id: str) -> None:
    session = db.get(TelegramCommandSession, sender_id)
    if session:
        session.mode = None
        db.flush()


def _is_gcd_mode(db: Session, sender_id: str) -> bool:
    session = db.get(TelegramCommandSession, sender_id)
    return bool(session and session.mode == "GCD")


def _is_seasonality_mode(db: Session, sender_id: str, recipient_id: str | None = None) -> bool:
    session = db.get(TelegramCommandSession, sender_id)
    return bool(
        session
        and session.mode == "SEASONALITY"
        and (recipient_id is None or session.recipient_id == recipient_id)
    )


def _set_group_gcd_mode(db: Session, sender_id: str, group_chat_id: str) -> None:
    _set_group_research_mode(db, sender_id, group_chat_id, "GCD")


def _set_group_research_mode(db: Session, sender_id: str, group_chat_id: str, mode: str) -> None:
    key = {"telegram_user_id": sender_id, "group_chat_id": group_chat_id}
    session = db.get(TelegramGroupCommandSession, key)
    if session is None:
        session = TelegramGroupCommandSession(**key, mode=mode)
        db.add(session)
    session.mode = mode
    db.flush()


def _clear_group_gcd_mode(db: Session, sender_id: str, group_chat_id: str) -> None:
    session = db.get(TelegramGroupCommandSession, {"telegram_user_id": sender_id, "group_chat_id": group_chat_id})
    if session:
        session.mode = None
        db.flush()


def _is_group_gcd_mode(db: Session, sender_id: str, group_chat_id: str) -> bool:
    session = db.get(TelegramGroupCommandSession, {"telegram_user_id": sender_id, "group_chat_id": group_chat_id})
    return bool(session and session.mode == "GCD")


def _is_group_seasonality_mode(db: Session, sender_id: str, group_chat_id: str) -> bool:
    session = db.get(TelegramGroupCommandSession, {"telegram_user_id": sender_id, "group_chat_id": group_chat_id})
    return bool(session and session.mode == "SEASONALITY")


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


def _record_reply(db: Session, recipient: TelegramRecipient, update_id: int, category: str, message: str, client: TelegramBotClient, *, markup: dict | None = None, part: int | None = None) -> bool:
    event_key = f"gcd-command:{update_id}" + (f":{part}" if part is not None else "")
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


def _record_ephemeral_reply(
    db: Session,
    group: TelegramRecipient,
    sender_id: str,
    update_id: int,
    part: int,
    category: str,
    message: str,
    client: TelegramBotClient,
) -> bool:
    """Audit a requester-only group reply without creating a public message."""
    event_key = f"seasonality-group:{update_id}:{sender_id}:{part}"
    existing = db.scalar(select(TelegramDelivery).where(
        TelegramDelivery.event_key == event_key,
        TelegramDelivery.recipient_id == group.recipient_id,
    ))
    if existing and existing.status == "SENT":
        return False
    delivery = existing or TelegramDelivery(
        delivery_id=f"tgs_{uuid4().hex}", event_key=event_key, recipient_id=group.recipient_id,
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
        message_id = client.send_ephemeral_message(group.chat_id, sender_id, message)
        delivery.provider_message_id = str(message_id) if message_id is not None else None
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
        return "GCD_QUERY_SUGGESTION", f"TradON • GCD research\n\nNo exact symbol found for “{symbol}”. Choose a confirmed symbol below; TradON will not guess a stock result.", _suggestion_markup(suggestions)
    return "GCD_QUERY_NOT_FOUND", f"TradON • GCD research\n\nNo listed symbol found for “{symbol}”. Try /gcd SYMBOL, for example /gcd RELIANCE.", None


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
    research_match = re.fullmatch(r"/(live|market|flow|research)(?:@[A-Za-z0-9_]+)?(?:\s+([A-Za-z0-9&._-]{1,32}))?", text, re.IGNORECASE)
    if research_match:
        return {**base, "kind": research_match.group(1).lower(), "symbol": _normalise_symbol(research_match.group(2) or ""), "view": "quick", "exit": False}
    if _EXIT_COMMAND.fullmatch(text):
        return {**base, "kind": "exit", "symbol": "", "view": None, "exit": True}
    if _HELP_COMMAND.fullmatch(text):
        return {**base, "kind": "menu", "symbol": "", "view": None, "exit": False}
    match = _COMMAND.fullmatch(text)
    if match:
        symbol = _normalise_symbol(match.group(1) or "")
        return {**base, "kind": "gcd", "symbol": symbol, "view": "full" if match.group(2) else "quick", "exit": False}
    match = _SEASONALITY_COMMAND.fullmatch(text)
    if match:
        arguments = str(match.group(1) or "").strip().split()
        if not arguments:
            return {**base, "kind": "seasonality", "symbol": "", "view": "quick", "exit": False}
        if arguments[0].lower() == "plan":
            scope = str(arguments[1] if len(arguments) > 1 else "LIQUID").upper()
            if len(arguments) > 2 or scope not in _PLANNER_SCOPES:
                return None
            return {**base, "kind": "seasonality_plan", "symbol": "", "view": "plan", "scope": scope, "exit": False}
        if len(arguments) > 2 or (len(arguments) == 2 and arguments[1].lower() != "detail"):
            return None
        return {
            **base,
            "kind": "seasonality",
            "symbol": _normalise_symbol(arguments[0]),
            "view": "detail" if len(arguments) == 2 else "quick",
            "exit": False,
        }
    if _SYMBOL.fullmatch(text):
        return {**base, "kind": "symbol", "symbol": _normalise_symbol(text), "view": "quick", "exit": False}
    return None


def _extended_research_messages(db: Session, kind: str, symbol: str) -> list[str]:
    if kind == 'live':
        from app.services.telegram_intraday_monitor import live_snapshot, render_live
        from app.services.market_data_freshness import INDIA_TIME
        return [render_live(live_snapshot(db, datetime.now(INDIA_TIME)))]
    from app.services.telegram_research_workflow import stock_snapshot, flow_card, index_overview, daily_flow_sections, split_messages
    from app.services.market_data_freshness import market_source_freshness
    freshness = market_source_freshness()
    if kind == 'market':
        raw_date = freshness.get('latest_price_date')
        if not raw_date:
            return ['📊 TradON • Market overview\nData as of: unavailable\nVerified data is pending.']
        as_of = date.fromisoformat(raw_date)
        sections = [index_overview(db, as_of)]
        if freshness.get('fresh'):
            from app.services.market_reports import latest_market_report
            from app.services.telegram_research_workflow import market_stock_rows
            from app.services.telegram_alerts import _market_row_groups, _compose_market_pulse_map, _compose_market_research_queue
            report = latest_market_report('DAILY')
            if report and report.get('market_date') == raw_date:
                leaders, laggards = _market_row_groups(report, market_stock_rows(db, report, as_of))
                sections.insert(0, _compose_market_pulse_map(report, leaders, laggards, as_of))
                sections.append(_compose_market_research_queue(leaders, laggards, as_of))
            sections.extend(daily_flow_sections(as_of))
        else:
            sections.insert(0, '⚠️ Historical view — ' + str(freshness.get('reason')))
        return split_messages('📊 TradON • Market overview', sections, as_of)
    if not symbol:
        return [f'TradON • {kind.title()} mode ready\n\nType a stock symbol, for example RELIANCE. Keep sending symbols until /exit.\nEvery result shows its source date.']
    snapshot = stock_snapshot(symbol)
    if not snapshot.get('as_of'):
        return [f'TradON • {symbol}\nData as of: unavailable\nNo exact stored symbol found. Check the NSE symbol spelling.']
    sections = [flow_card(snapshot)]
    if kind == 'research':
        seasonality, _ = _seasonality_stock_reply(db, symbol)
        _, gcd, _ = _reply_for_symbol(db, symbol, 'quick')
        sections.extend([seasonality, gcd])
    return split_messages(f'🔎 TradON • {symbol} {kind.title()}', sections, snapshot['as_of'])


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
                # New research modes use the existing member-only group
                # transport, with no public research or personal watchlist data.
                active_session = db.get(TelegramGroupCommandSession, {"telegram_user_id": command["sender_id"], "group_chat_id": command["chat_id"]}) if group else db.get(TelegramCommandSession, command["sender_id"])
                mode_kind = str(active_session.mode or '').lower() if active_session else ''
                research_kind = command['kind'] if command['kind'] in {'live', 'market', 'flow', 'research'} else mode_kind if command['kind'] == 'symbol' and mode_kind in {'flow', 'research'} else None
                if research_kind:
                    recipient = group or _authorised_personal_recipient(db, command['sender_id'], command['chat_id'], command['chat_type'])
                    if not recipient:
                        counts['ignored'] += 1
                        continue
                    if research_kind in {'flow', 'research'}:
                        if group:
                            _set_group_research_mode(db, command['sender_id'], command['chat_id'], research_kind.upper())
                        else:
                            session = _seasonality_session(db, command['sender_id'], recipient)
                            session.mode = research_kind.upper()
                    try:
                        client.send_chat_action(command['chat_id'])
                    except TelegramBotError:
                        pass
                    messages = _extended_research_messages(db, research_kind, command['symbol'])
                    for part, message in enumerate(messages, 1):
                        success = _record_ephemeral_reply(db, group, command['sender_id'], update_id, part, 'RESEARCH_' + research_kind.upper(), message, client) if group else _record_reply(db, recipient, update_id, 'RESEARCH_' + research_kind.upper(), message, client, part=part)
                        counts['replied' if success else 'failed'] += 1
                    continue
                if group:
                    if command["kind"] in {"seasonality", "seasonality_plan"}:
                        _set_group_research_mode(db, command["sender_id"], command["chat_id"], "SEASONALITY")
                        # Strict family-group privacy: use a direct slash
                        # command. A bare symbol itself would remain visible
                        # in the chat even though JOVADO's reply is private.
                        if command["kind"] == "seasonality" and not command["symbol"]:
                            messages = [_seasonality_mode_message(group=True)]
                            category = "SEASONALITY_GROUP_MODE"
                        elif command["kind"] == "seasonality_plan":
                            messages = _planner_messages(scope=str(command.get("scope") or "LIQUID"))
                            category = "SEASONALITY_GROUP_PLAN"
                        else:
                            message, _ = _seasonality_stock_reply(
                                db, command["symbol"], detail=str(command.get("view") or "quick") == "detail",
                            )
                            messages = [message]
                            category = "SEASONALITY_GROUP_STOCK"
                        sent = 0
                        for part, message in enumerate(messages, start=1):
                            if _record_ephemeral_reply(db, group, command["sender_id"], update_id, part, category, message, client):
                                sent += 1
                            else:
                                counts["failed"] += 1
                        counts["replied"] += sent
                        continue
                    if command["exit"]:
                        _clear_group_gcd_mode(db, command["sender_id"], command["chat_id"])
                        message = "TradON • Research mode\n\nThe active research mode is closed. Send /gcd or /seasonality whenever you want another private check."
                        category = "GROUP_MODE_EXIT"
                    elif command["kind"] == "menu":
                        message = (
                            "TradON • Research in this group\n\n"
                            "GCD: send /gcd, then a stock symbol.\n"
                            "Seasonality: send /seasonality RELIANCE directly; it stays visible only to you.\n\n"
                            "Use /menu in your personal TradON chat for the full guide."
                        )
                        category = "GROUP_HELP"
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
                        # Do not create a public group trace for an accidental
                        # bare symbol. The direct Seasonality form preserves
                        # requester-only privacy; GCD can still be started
                        # explicitly with /gcd.
                        message = (
                            "TradON • Choose a private research command\n\n"
                            "Seasonality: /seasonality RELIANCE\n"
                            "GCD: /gcd RELIANCE"
                        )
                        if _record_ephemeral_reply(
                            db, group, command["sender_id"], update_id, 1,
                            "GROUP_MODE_REQUIRED", message, client,
                        ):
                            counts["replied"] += 1
                        else:
                            counts["failed"] += 1
                        continue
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
                    if _record_reply(db, recipient, update_id, "GCD_MODE_EXIT", "TradON • Research menu\n\nGCD mode is closed. Type /menu when you want to start another research mode.", client):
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
                elif command["kind"] == "seasonality_plan":
                    _seasonality_session(db, command["sender_id"], recipient)
                    try:
                        client.send_chat_action(recipient.chat_id)
                    except TelegramBotError:
                        pass
                    sent = 0
                    for part, message in enumerate(_planner_messages(scope=str(command.get("scope") or "LIQUID")), start=1):
                        if _record_reply(db, recipient, update_id, "SEASONALITY_PLAN", message, client, part=part):
                            sent += 1
                        else:
                            counts["failed"] += 1
                    counts["replied"] += sent
                elif command["kind"] == "seasonality":
                    _seasonality_session(db, command["sender_id"], recipient)
                    if not command["symbol"]:
                        message = _seasonality_mode_message()
                        category = "SEASONALITY_MODE_STARTED"
                    else:
                        try:
                            client.send_chat_action(recipient.chat_id)
                        except TelegramBotError:
                            pass
                        message, _ = _seasonality_stock_reply(
                            db, command["symbol"], detail=str(command.get("view") or "quick") == "detail",
                        )
                        category = "SEASONALITY_STOCK"
                    if _record_reply(db, recipient, update_id, category, message, client):
                        counts["replied"] += 1
                    else:
                        counts["failed"] += 1
                elif command["kind"] == "symbol" and _is_seasonality_mode(db, command["sender_id"], recipient.recipient_id):
                    _seasonality_session(db, command["sender_id"], recipient)
                    try:
                        client.send_chat_action(recipient.chat_id)
                    except TelegramBotError:
                        pass
                    message, _ = _seasonality_stock_reply(db, command["symbol"])
                    if _record_reply(db, recipient, update_id, "SEASONALITY_STOCK", message, client):
                        counts["replied"] += 1
                    else:
                        counts["failed"] += 1
                elif command["kind"] == "symbol" and not _is_gcd_mode(db, command["sender_id"]):
                    message = (
                        "TradON • Choose a research mode\n\n"
                        "Start with /gcd or /seasonality, then type one stock symbol, for example RELIANCE. "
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
                        "TradON • GCD mode ready\n\n"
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
