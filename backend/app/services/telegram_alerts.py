"""Safe, explicit message composition and delivery for JOVADO Telegram alerts.

Research ideas may be shared with a family group only after the user explicitly
presses send.  Personal portfolio events deliberately do not use this module
yet: they need their own private-only event wiring and can never fall through
to a group recipient by accident.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Iterable
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models.gcd_cycle_radar import GcdCycleRadarCandidate
from app.db.models.telegram import TelegramAlertPolicy, TelegramDelivery, TelegramRecipient
from app.services.telegram_bot import TelegramBotClient, TelegramBotError


@dataclass(frozen=True)
class ResearchAlert:
    symbol: str
    status: str
    sources: str
    reason: str
    review_zone: str | None = None
    invalidation: str | None = None
    context: str | None = None
    as_of: str | None = None


GCD_POLICY_KEY = "GCD_RESEARCH_AUTOMATION"
SEASONALITY_POLICY_KEY = "SEASONALITY_MONTHLY_PLANNER"


def _telegram_date(value: object | None) -> str:
    """Use one compact, India-friendly date format in every alert message."""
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
    """Make Telegram research status scannable without inventing text colour.

    Telegram bot messages cannot set arbitrary text colours.  A short stable
    emoji key gives the same visual priority while keeping the exact state in
    text alongside it for accessibility and search.
    """
    normalized = str(value or "").strip().upper().replace(" ", "_")
    if normalized in {"ALIGNED", "VALIDATED", "SUPPORTIVE", "RISING", "ACCUMULATION", "READY", "READY_FOR_REVIEW", "ACTIVE", "BUILDING", "CONFIRMED", "CLEAN"}:
        return "🟢"
    if normalized in {"PARTIAL", "MIXED", "NEUTRAL", "WATCH_CLOSELY", "WATCHING", "WAIT", "UPCOMING", "STABLE", "CAUTION", "RECOVERED", "CYCLE_ONLY"}:
        return "🟡"
    if normalized in {"CONFLICTING", "AGAINST", "FALLING", "BEARISH", "DISTRIBUTION", "FAILED", "DOWN", "NOT_ALIGNED"}:
        return "🔴"
    return "⚪"


def gcd_policy_payload(policy: TelegramAlertPolicy | None) -> dict[str, object]:
    """Return the public, non-secret automatic GCD policy state."""
    return {
        "policy_key": GCD_POLICY_KEY,
        "enabled": bool(policy.enabled) if policy else False,
        "personal_enabled": bool(policy.personal_enabled) if policy else True,
        "group_enabled": bool(policy.group_enabled) if policy else True,
        "monthly_plan_enabled": bool(policy.monthly_plan_enabled) if policy else True,
        "upcoming_enabled": bool(policy.upcoming_enabled) if policy else True,
        "focus_enabled": bool(policy.focus_enabled) if policy else True,
        "active_priority_enabled": bool(policy.active_priority_enabled) if policy else True,
        "schedule": {
            "monthly_plan": "Once during the final 7 calendar days before a new month.",
            "upcoming": "Once when a qualifying cycle is 3–5 calendar days away.",
            "focus": "Once when a fully aligned cycle is 0–2 calendar days away.",
            "active_priority": "Once per active cycle after all core and participation checks pass.",
        },
        "gate": {
            "direction": "Bullish only",
            "historical_evidence": "At least 5 years, 70% historical win rate and a passed 2-year held-out validation",
            "active_confirmation": "Seasonality + Daily + Weekly alignment, supportive market/sector regime, with at least 3 of 4 participation checks",
        },
    }


def get_or_create_gcd_policy(db: Session) -> TelegramAlertPolicy:
    policy = db.get(TelegramAlertPolicy, GCD_POLICY_KEY)
    if policy is None:
        policy = TelegramAlertPolicy(policy_key=GCD_POLICY_KEY, enabled=False)
        db.add(policy)
        db.flush()
    return policy


def get_or_create_seasonality_policy(db: Session) -> TelegramAlertPolicy:
    """Enable the approved plain-message monthly planner by default.

    This is purposefully a separate policy from GCD: Seasonality has its own
    7-day planning calendar and never depends on a GCD qualification gate.
    """
    policy = db.get(TelegramAlertPolicy, SEASONALITY_POLICY_KEY)
    if policy is None:
        policy = TelegramAlertPolicy(
            policy_key=SEASONALITY_POLICY_KEY,
            enabled=True,
            personal_enabled=True,
            group_enabled=True,
            monthly_plan_enabled=True,
            upcoming_enabled=False,
            focus_enabled=False,
            active_priority_enabled=False,
        )
        db.add(policy)
        db.flush()
    return policy


def compose_research_alert(alert: ResearchAlert) -> str:
    """Return a recipient-safe research message with no personal trade data."""
    lines = [
        "JOVADO • Research candidate",
        f"{alert.symbol} — {alert.status}",
        f"Source: {alert.sources}",
        f"Why it is on the radar: {alert.reason}",
    ]
    if alert.review_zone:
        lines.append(f"Review zone: {alert.review_zone}")
    if alert.invalidation:
        lines.append(f"Invalidation reference: {alert.invalidation}")
    if alert.context:
        lines.append(f"Context: {alert.context}")
    if alert.as_of:
        lines.append(f"As of: {alert.as_of}")
    lines.extend([
        "",
        "Research alert only — review the live chart, liquidity and your own risk before acting. Not an automatic trade call.",
    ])
    return "\n".join(lines)

def deliver_manual_research_alert(
    db: Session,
    token: str,
    alert: ResearchAlert,
    recipient_types: Iterable[str],
) -> dict[str, object]:
    """Send one user-approved research idea to enabled selected receivers.

    This intentionally accepts only the safe research payload above. Quantity,
    capital, entry records, P&L and portfolio values cannot be sent through
    this function.
    """
    wanted_types = {item.upper() for item in recipient_types}
    recipients = [
        recipient
        for recipient in db.query(TelegramRecipient).all()
        if recipient.enabled and recipient.recipient_type in wanted_types
    ]
    if not recipients:
        return {"message": "No enabled selected Telegram receiver is available.", "sent": [], "failed": []}

    message = compose_research_alert(alert)
    sent: list[dict[str, str]] = []
    failed: list[dict[str, str]] = []
    client = TelegramBotClient(token)
    event_key = f"manual-research:{uuid4().hex}"
    for recipient in recipients:
        delivery = TelegramDelivery(
            delivery_id=f"tgd_{uuid4().hex}",
            event_key=event_key,
            recipient_id=recipient.recipient_id,
            category="RESEARCH_ALERT",
            message_preview=message,
            status="QUEUED",
            attempted_at=datetime.now(timezone.utc),
        )
        db.add(delivery)
        db.flush()
        try:
            delivery.provider_message_id = client.send_message(recipient.chat_id, message)
            delivery.status = "SENT"
            delivery.delivered_at = datetime.now(timezone.utc)
            sent.append({"recipient": recipient.label, "recipient_type": recipient.recipient_type})
        except TelegramBotError as exc:
            delivery.status = "FAILED"
            delivery.error_message = str(exc)
            failed.append({"recipient": recipient.label, "error": str(exc)})
    db.commit()
    return {"message": message, "sent": sent, "failed": failed}


def _candidate_rows(db: Session, as_of: date) -> list[dict]:
    rows = db.scalars(
        select(GcdCycleRadarCandidate).where(GcdCycleRadarCandidate.as_of_date == as_of)
    ).all()
    out: list[dict] = []
    for row in rows:
        for candidate in (row.payload or {}).get("candidates", []):
            if isinstance(candidate, dict):
                out.append(candidate)
    # Older Radar batches predate the industry snapshot.  Read the one master
    # classification table here rather than creating a second copy solely for
    # Telegram; the next completed Radar batch persists the same identity.
    symbols = sorted({str(candidate.get("symbol") or "") for candidate in out if candidate.get("symbol")})
    if not symbols:
        return out
    rows = db.execute(
        text("SELECT symbol, sector, industry FROM india.sectors WHERE symbol = ANY(:symbols)"),
        {"symbols": symbols},
    ).mappings().all()
    identity = {
        str(row["symbol"]): {"sector": row["sector"], "industry": row["industry"]}
        for row in rows
    }
    return [
        {
            **candidate,
            "sector": candidate.get("sector") or identity.get(str(candidate.get("symbol")), {}).get("sector"),
            "industry": candidate.get("industry") or identity.get(str(candidate.get("symbol")), {}).get("industry"),
        }
        for candidate in out
    ]


def _core_gcd(candidate: dict) -> bool:
    cycle = candidate.get("cycle") or {}
    validation = candidate.get("validation") or cycle.get("validation") or {}
    return (
        cycle.get("direction") == "bullish"
        and int(cycle.get("sample_years") or 0) >= 5
        and float(cycle.get("win_rate_pct") or 0) >= 70.0
        and validation.get("status") == "VALIDATED"
    )


def _participation(candidate: dict) -> tuple[int, bool]:
    """Return positive confirmation count and any explicit negative signal."""
    data = candidate.get("participation") or {}
    delivery = data.get("delivery") or {}
    pre_cycle_delivery = data.get("pre_cycle_delivery") or {}
    volume = data.get("volume") or {}
    obv = data.get("obv") or {}
    reaction = data.get("reaction") or {}
    positive = 0
    if obv.get("trend") == "RISING" or obv.get("divergence") == "BULLISH":
        positive += 1
    if float(volume.get("vs_own_20d") or 0) >= 0.80:
        positive += 1
    if (
        pre_cycle_delivery.get("signal") == "BUILDING"
        or delivery.get("trend") == "RISING"
        or float(delivery.get("vs_own_20d") or 0) >= 1.10
    ):
        positive += 1
    if reaction.get("label") == "ACCUMULATION":
        positive += 1
    negative = obv.get("divergence") == "BEARISH" or reaction.get("label") == "DISTRIBUTION"
    return positive, negative


def _fully_aligned(candidate: dict) -> bool:
    technical = candidate.get("technical") or {}
    regime = candidate.get("market_regime") or {}
    return (
        candidate.get("stage") == "READY_FOR_REVIEW"
        and (candidate.get("seasonality") or {}).get("status") == "ALIGNED"
        and (technical.get("daily") or {}).get("cycle_alignment") == "ALIGNED"
        and (technical.get("weekly") or {}).get("cycle_alignment") == "ALIGNED"
        and regime.get("overall") == "SUPPORTIVE"
    )


def _cycle_line(candidate: dict) -> str:
    cycle = candidate.get("cycle") or {}
    validation = candidate.get("validation") or cycle.get("validation") or {}
    seasonality = candidate.get("seasonality") or {}
    participation = candidate.get("participation") or {}
    delivery = participation.get("delivery") or {}
    obv = participation.get("obv") or {}
    context = []
    if seasonality.get("status"):
        context.append(f"{_signal_icon(seasonality['status'])} Seasonality {str(seasonality['status']).title()}")
    if delivery.get("trend"):
        context.append(f"{_signal_icon(delivery['trend'])} Delivery {str(delivery['trend']).title()}")
    if obv.get("trend"):
        context.append(f"{_signal_icon(obv['trend'])} OBV {str(obv['trend']).title()}")
    context_line = f"\n  ↳ {' · '.join(context)}" if context else ""
    return (
        f"• {candidate.get('symbol', 'SYMBOL')} · starts {_telegram_date(cycle.get('anchor_date'))} · "
        f"{cycle.get('sample_years', 0)}Y / {cycle.get('win_rate_pct', 0)}% win · {str(validation.get('status') or 'UNPROVEN').title()}{context_line}"
    )


def _clustered_cycle_lines(candidates: list[dict]) -> list[str]:
    """Present theme clusters without removing a single qualifying result."""
    by_sector: dict[str, list[dict]] = {}
    for candidate in candidates:
        sector = str(candidate.get("sector") or "Sector unavailable")
        by_sector.setdefault(sector, []).append(candidate)

    lines: list[str] = []
    for sector, sector_candidates in by_sector.items():
        sector_symbols = {str(candidate.get("symbol") or "") for candidate in sector_candidates}
        clustered_sector = sector != "Sector unavailable" and len(sector_symbols) > 1
        if clustered_sector:
            lines.extend([f"📌 SECTOR CLUSTER · {sector} · {len(sector_symbols)} stocks", ""])

        by_industry: dict[str, list[dict]] = {}
        for candidate in sector_candidates:
            industry = str(candidate.get("industry") or "Industry unavailable")
            by_industry.setdefault(industry, []).append(candidate)
        for industry, industry_candidates in by_industry.items():
            industry_symbols = {str(candidate.get("symbol") or "") for candidate in industry_candidates}
            clustered_industry = industry != "Industry unavailable" and len(industry_symbols) > 1
            if clustered_industry:
                prefix = "  " if clustered_sector else ""
                lines.append(f"{prefix}↳ Industry cluster · {industry} · {len(industry_symbols)} stocks")
            for candidate in industry_candidates:
                bullet = _cycle_line(candidate)
                lines.append(f"  {bullet}" if clustered_sector or clustered_industry else bullet)
        if clustered_sector:
            lines.append("")
    return lines


def _compose_gcd_digest(title: str, candidates: list[dict], as_of: date, intro: str) -> str:
    lines = [f"🗓️ JOVADO • {title}", "", intro, ""]
    lines.extend(_clustered_cycle_lines(candidates))
    lines.extend([
        "",
        f"Data as of: {_telegram_date(as_of)}",
        "Research alert only — review the live chart and your own risk before acting. Not an automatic trade call.",
    ])
    return "\n".join(lines)


def _compose_active_priority(candidate: dict, as_of: date) -> str:
    cycle = candidate.get("cycle") or {}
    participation = candidate.get("participation") or {}
    delivery = participation.get("delivery") or {}
    pre_cycle_delivery = participation.get("pre_cycle_delivery") or {}
    volume = participation.get("volume") or {}
    obv = participation.get("obv") or {}
    reaction = participation.get("reaction") or {}
    validation = candidate.get("validation") or cycle.get("validation") or {}
    risk = candidate.get("risk_profile") or cycle.get("risk_profile") or {}
    regime = candidate.get("market_regime") or {}
    lines = [
        "JOVADO • High-Conviction GCD Research",
        f"{candidate.get('symbol', 'SYMBOL')} — Bullish cycle active",
        f"Theme: {candidate.get('sector') or 'Sector unavailable'} · {candidate.get('industry') or 'Industry unavailable'}",
        "",
        "Cycle evidence",
        f"• {cycle.get('sample_years', 0)} years · {cycle.get('win_rate_pct', 0)}% historical win rate",
        f"• Held-out validation: {_signal_icon(validation.get('status'))} {str(validation.get('status') or 'UNPROVEN').title()} · {validation.get('test_years', 0)} year(s) · {validation.get('test_win_rate_pct', '—')}% win",
        f"• Expected window: {_telegram_date(cycle.get('anchor_date'))} onwards · {cycle.get('window_sessions', 15)} trading sessions",
        f"• Seasonality: {_signal_icon((candidate.get('seasonality') or {}).get('status'))} {str((candidate.get('seasonality') or {}).get('status') or 'Unavailable').title()} · Daily and Weekly alignment confirmed",
        f"• Market regime: {_signal_icon(regime.get('overall'))} {str(regime.get('overall') or 'UNAVAILABLE').title()} · historical range: {str(risk.get('status') or 'UNAVAILABLE').title()}",
        "",
        "Market participation",
        f"• OBV: {_signal_icon(obv.get('trend'))} {obv.get('trend', 'Unavailable').title()} · divergence: {obv.get('divergence', 'NONE').title()}",
        f"• Volume: {volume.get('vs_own_20d', '—')}× 20D average",
        f"• Delivery: {_signal_icon(delivery.get('trend'))} {delivery.get('trend', 'Unavailable').title()} · 5D {delivery.get('avg_5d_pct', '—')}% / 20D {delivery.get('avg_20d_pct', '—')}%",
        f"• Pre-cycle delivery: {_signal_icon(pre_cycle_delivery.get('signal'))} {pre_cycle_delivery.get('signal', 'Unavailable').title()} · 5D {pre_cycle_delivery.get('five_vs_20d', '—')}× / 15D {pre_cycle_delivery.get('fifteen_vs_20d', '—')}× own 20D",
        f"• Price reaction: {_signal_icon(reaction.get('label'))} {reaction.get('label', 'Unavailable').title()}",
        "",
        f"Data as of: {_telegram_date(as_of)}",
        "Research alert only — review the live chart and your own risk before acting. Not an automatic trade call.",
    ]
    return "\n".join(lines)


def _eligible_recipients(db: Session, policy: TelegramAlertPolicy) -> list[TelegramRecipient]:
    allowed: set[str] = set()
    if policy.personal_enabled:
        allowed.add("PERSONAL")
    if policy.group_enabled:
        allowed.add("GROUP")
    return [
        recipient for recipient in db.scalars(select(TelegramRecipient)).all()
        if recipient.enabled and recipient.recipient_type.upper() in allowed
    ]


def _deliver_event(
    db: Session, token: str, policy: TelegramAlertPolicy, *, event_key: str, category: str, message: str
) -> dict[str, int]:
    recipients = _eligible_recipients(db, policy)
    if not recipients:
        return {"sent": 0, "skipped": 0, "failed": 0}
    client = TelegramBotClient(token)
    sent = skipped = failed = 0
    for recipient in recipients:
        existing = db.scalar(
            select(TelegramDelivery).where(
                TelegramDelivery.event_key == event_key,
                TelegramDelivery.recipient_id == recipient.recipient_id,
            )
        )
        if existing and existing.status == "SENT":
            skipped += 1
            continue
        delivery = existing or TelegramDelivery(
            delivery_id=f"tgd_{uuid4().hex}",
            event_key=event_key,
            recipient_id=recipient.recipient_id,
            category=category,
            message_preview=message,
            status="QUEUED",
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
            delivery.provider_message_id = client.send_message(recipient.chat_id, message)
            delivery.status = "SENT"
            delivery.delivered_at = datetime.now(timezone.utc)
            sent += 1
        except TelegramBotError as exc:
            delivery.status = "FAILED"
            delivery.error_message = str(exc)
            failed += 1
    db.commit()
    return {"sent": sent, "skipped": skipped, "failed": failed}


def dispatch_gcd_cycle_alerts(db: Session, token: str | None, as_of: date) -> dict[str, object]:
    """Deliver deduplicated, policy-approved GCD research alerts.

    This runs only after the daily pipeline has completed fresh data and a
    persisted GCD radar batch.  It never calculates market data itself.
    """
    policy = db.get(TelegramAlertPolicy, GCD_POLICY_KEY)
    if not policy or not policy.enabled:
        return {"status": "DISABLED", "reason": "GCD automatic alerts are paused."}
    if not token:
        return {"status": "SKIPPED", "reason": "Telegram bot token is not configured."}

    candidates = [candidate for candidate in _candidate_rows(db, as_of) if _core_gcd(candidate)]
    if not candidates:
        return {"status": "READY", "events": [], "reason": "No qualifying bullish GCD candidates in the completed batch."}

    events: list[tuple[str, str, str]] = []
    next_month = (as_of.replace(day=28) + timedelta(days=4)).replace(day=1)
    days_to_next_month = (next_month - as_of).days
    if policy.monthly_plan_enabled and days_to_next_month <= 7:
        monthly = [
            candidate for candidate in candidates
            if str((candidate.get("cycle") or {}).get("anchor_date", "")).startswith(next_month.strftime("%Y-%m"))
        ]
        monthly.sort(key=lambda item: (-float((item.get("cycle") or {}).get("win_rate_pct") or 0), -int((item.get("cycle") or {}).get("sample_years") or 0), -float(item.get("priority") or 0)))
        if monthly:
            events.append((
                f"gcd-monthly-plan:{next_month.strftime('%Y-%m')}",
                "GCD_MONTHLY_PLAN",
                _compose_gcd_digest(
                    f"{next_month.strftime('%B')} GCD Calendar · Quick Digest",
                    monthly[:12],
                    as_of,
                    "Planning watchlist — these historical bullish cycles are due next month. Confirmation will be checked closer to each date.",
                ),
            ))

    upcoming = [
        candidate for candidate in candidates
        if (candidate.get("cycle") or {}).get("state") == "UPCOMING" and 3 <= int((candidate.get("cycle") or {}).get("days_to_window") or 999) <= 5
    ]
    if policy.upcoming_enabled and upcoming:
        upcoming.sort(key=lambda item: (int((item.get("cycle") or {}).get("days_to_window") or 999), -float(item.get("priority") or 0)))
        events.append((
            f"gcd-upcoming:{as_of.isoformat()}",
            "GCD_UPCOMING",
            _compose_gcd_digest("GCD Quick Digest", upcoming[:12], as_of, "These qualifying cycles are approaching. Add them to your review list; this is not an entry signal."),
        ))

    focus = [
        candidate for candidate in candidates
        if (candidate.get("cycle") or {}).get("state") == "UPCOMING"
        and 0 <= int((candidate.get("cycle") or {}).get("days_to_window") or 999) <= 2
        and _fully_aligned(candidate)
        and not _participation(candidate)[1]
    ]
    if policy.focus_enabled and focus:
        focus.sort(key=lambda item: (int((item.get("cycle") or {}).get("days_to_window") or 999), -float(item.get("priority") or 0)))
        events.append((
            f"gcd-focus:{as_of.isoformat()}",
            "GCD_FOCUS",
            _compose_gcd_digest("GCD Focus Digest", focus[:12], as_of, "These cycles are close and their seasonal and technical confirmation is aligned. Review the live chart before any decision."),
        ))

    if policy.active_priority_enabled:
        for candidate in candidates:
            cycle = candidate.get("cycle") or {}
            positives, negative = _participation(candidate)
            if cycle.get("state") == "ACTIVE" and _fully_aligned(candidate) and positives >= 3 and not negative:
                events.append((
                    f"gcd-active:{candidate.get('symbol')}:{cycle.get('cycle_id')}:{cycle.get('anchor_date')}",
                    "GCD_ACTIVE_PRIORITY",
                    _compose_active_priority(candidate, as_of),
                ))

    outcomes: list[dict[str, object]] = []
    for event_key, category, message in events:
        outcome = _deliver_event(db, token, policy, event_key=event_key, category=category, message=message)
        outcomes.append({"category": category, **outcome})
    return {"status": "READY", "events": outcomes, "eligible_candidates": len(candidates)}


def dispatch_seasonality_monthly_plan(db: Session, token: str | None, as_of: date) -> dict[str, object]:
    """Send the approved complete next-month planner during its 7-day window.

    The event key keeps the automatic message idempotent even if the daily
    data job retries.  Planner construction uses the shared Seasonality master
    and attaches Delivery, OBV and GCD as visible context only.
    """
    policy = get_or_create_seasonality_policy(db)
    if not policy.enabled or not policy.monthly_plan_enabled:
        return {"status": "DISABLED", "reason": "Seasonality monthly planner is paused."}
    if not token:
        return {"status": "SKIPPED", "reason": "Telegram bot token is not configured."}
    next_month = (as_of.replace(day=28) + timedelta(days=4)).replace(day=1)
    if (next_month - as_of).days > 7:
        return {
            "status": "READY",
            "reason": "The monthly planner runs during the final 7 calendar days before the next month.",
            "target_month": next_month.isoformat(),
        }
    # Imported here to keep command processing independent from automatic
    # delivery during app startup. The function is pure formatting over the
    # canonical Seasonality engine; it performs no Telegram action itself.
    from app.services.telegram_gcd_queries import _planner_messages

    messages = _planner_messages(target_month=next_month.month)
    outcomes: list[dict[str, object]] = []
    month_key = next_month.strftime("%Y-%m")
    for part, message in enumerate(messages, start=1):
        outcome = _deliver_event(
            db,
            token,
            policy,
            event_key=f"seasonality-monthly-plan:{month_key}:{part}",
            category="SEASONALITY_MONTHLY_PLAN",
            message=message,
        )
        outcomes.append({"part": part, **outcome})
    return {"status": "READY", "target_month": next_month.isoformat(), "events": outcomes}


def _format_rupees(value: object) -> str:
    try:
        return f"₹{float(value):,.2f}"
    except (TypeError, ValueError):
        return "price unavailable"


def _seasonality_line(candidate: dict) -> str:
    """One compact, TAOS-style planner row for a seasonal stock.

    The planner intentionally gives a person only the few facts needed to
    decide whether a symbol deserves a chart review.  The complete evidence
    stays available in the JOVADO Seasonality workspace; Telegram should not
    become a dense data dump.
    """
    delivery = candidate.get("delivery") or {}
    obv = delivery.get("obv") or {}
    gcd = candidate.get("gcd") or {}
    price = candidate.get("price") or {}
    gcd_label = "no current GCD window"
    if gcd.get("status") == "READY":
        days = gcd.get("days_to_window")
        state = str(gcd.get("state") or "cycle").replace("_", " ").title()
        gcd_label = f"GCD {state}" + (f" · {days}D" if days is not None else "")
    return "\n".join([
        f"• {candidate.get('symbol', 'SYMBOL')} · {_format_rupees(price.get('close'))}",
        f"  🟢 {float(candidate.get('avg_return') or 0):+.2f}% avg · {float(candidate.get('win_rate') or 0):.0f}% win · {candidate.get('years', 0)}Y",
        f"  Flow: {_signal_icon(delivery.get('baseline_trend'))} Delivery / {_signal_icon(obv.get('trend'))} OBV · {gcd_label}",
    ])


def _clustered_seasonality_lines(candidates: list[dict]) -> list[str]:
    """Keep every seasonal result while making shared themes scannable."""
    by_sector: dict[str, list[dict]] = {}
    for candidate in candidates:
        by_sector.setdefault(str(candidate.get("sector") or "Sector unavailable"), []).append(candidate)
    lines: list[str] = []
    for sector, sector_candidates in by_sector.items():
        sector_symbols = {str(item.get("symbol") or "") for item in sector_candidates}
        sector_clustered = sector != "Sector unavailable" and len(sector_symbols) > 1
        if sector_clustered:
            lines.extend([f"📌 SECTOR CLUSTER · {sector} · {len(sector_symbols)} stocks", ""])
        by_industry: dict[str, list[dict]] = {}
        for candidate in sector_candidates:
            by_industry.setdefault(str(candidate.get("industry") or "Industry unavailable"), []).append(candidate)
        for industry, industry_candidates in by_industry.items():
            industry_symbols = {str(item.get("symbol") or "") for item in industry_candidates}
            industry_clustered = industry != "Industry unavailable" and len(industry_symbols) > 1
            if industry_clustered:
                prefix = "  " if sector_clustered else ""
                lines.append(f"{prefix}↳ Industry cluster · {industry} · {len(industry_symbols)} stocks")
            for candidate in industry_candidates:
                line = _seasonality_line(candidate)
                lines.append(f"  {line}" if sector_clustered or industry_clustered else line)
        if sector_clustered:
            lines.append("")
    return lines


def _seasonality_tradable(candidate: dict) -> bool:
    price = candidate.get("price") or {}
    delivery = candidate.get("delivery") or {}
    liquidity = delivery.get("liquidity") or {}
    try:
        return float(price.get("close") or 0) >= 20 and float(liquidity.get("avg_turnover_20d") or 0) >= 5_000_000
    except (TypeError, ValueError):
        return False


def _compose_seasonality_digest(
    target_month: date,
    candidates: list[dict],
    review_count: int,
    as_of: date,
    *,
    bearish_fno: list[dict] | None = None,
) -> str:
    """Compact automatic plan: Bullish shortlist plus Bearish F&O watchlist.

    The full filtered universe remains available through the on-demand
    Seasonality planner. The automatic alert is deliberately a quick planning
    view, matching the approved TAOS-style mobile format.
    """
    selected = candidates[:3]
    bearish_selected = list(bearish_fno or [])[:3]
    lines = [
        f"📈 JOVADO • {target_month.strftime('%B')} Seasonality Planner",
        "",
        "Historical seasonality with current flow context — review the live chart before any decision.",
        "",
    ]
    if selected:
        lines.extend(["🟢 BULLISH SHORTLIST", ""])
    for rank, candidate in enumerate(selected, start=1):
        delivery = candidate.get("delivery") or {}
        obv = delivery.get("obv") or {}
        gcd = candidate.get("gcd") or {}
        price = candidate.get("price") or {}
        state = str(gcd.get("state") or "").replace("_", " ").title()
        days = gcd.get("days_to_window")
        gcd_label = "No GCD window"
        if gcd.get("status") == "READY":
            gcd_label = f"GCD {state}" + (f" · {days}D" if days is not None else "")
        lines.extend([
            f"{rank}. {candidate.get('symbol', 'SYMBOL')} · {_format_rupees(price.get('close'))}",
            f"   🟢 {float(candidate.get('avg_return') or 0):+.2f}% avg · {float(candidate.get('win_rate') or 0):.0f}% win · {candidate.get('years', 0)}Y",
            f"   Flow: {_signal_icon(delivery.get('baseline_trend'))} Delivery / {_signal_icon(obv.get('trend'))} OBV · {gcd_label}",
            "",
        ])
    if bearish_selected:
        lines.extend(["📉 BEARISH F&O WATCHLIST", ""])
        for rank, candidate in enumerate(bearish_selected, start=1):
            delivery = candidate.get("delivery") or {}
            obv = delivery.get("obv") or {}
            price = candidate.get("price") or {}
            loss_rate = 100 - float(candidate.get("win_rate") or 0)
            lines.extend([
                f"{rank}. {candidate.get('symbol', 'SYMBOL')} · {_format_rupees(price.get('close'))}",
                f"   🔴 {float(candidate.get('avg_return') or 0):+.2f}% avg · {loss_rate:.0f}% historical loss · {candidate.get('years', 0)}Y",
                f"   Flow: {_signal_icon(delivery.get('baseline_trend'))} Delivery / {_signal_icon(obv.get('trend'))} OBV",
                "",
            ])
    if not selected and not bearish_selected:
        lines.extend(["No locally stored seasonal rows are ready for this monthly plan.", ""])
    hidden_qualified = max(0, len(candidates) - len(selected))
    if hidden_qualified or review_count:
        lines.extend([
            f"More to review: {hidden_qualified} qualified + {review_count} below the price/liquidity gate.",
            "Use /seasonality in Telegram for an individual stock's current and next-month read.",
        ])
    lines.extend([
        "",
        f"Data as of: {_telegram_date(as_of)}",
        "Research alert only — review the live chart, liquidity and your own risk before acting. Not an automatic trade call.",
    ])
    return "\n".join(lines)
