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

from sqlalchemy import select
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
    return out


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
    return (
        f"• {candidate.get('symbol', 'SYMBOL')} · {cycle.get('anchor_date', 'date pending')} · "
        f"{cycle.get('sample_years', 0)}Y / {cycle.get('win_rate_pct', 0)}% win · {str(validation.get('status') or 'UNPROVEN').title()}"
    )


def _compose_gcd_digest(title: str, candidates: list[dict], as_of: date, intro: str) -> str:
    lines = [f"JOVADO • {title}", "", intro, ""]
    lines.extend(_cycle_line(candidate) for candidate in candidates)
    lines.extend([
        "",
        f"Data as of: {as_of.isoformat()}",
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
        "",
        "Cycle evidence",
        f"• {cycle.get('sample_years', 0)} years · {cycle.get('win_rate_pct', 0)}% historical win rate",
        f"• Held-out validation: {str(validation.get('status') or 'UNPROVEN').title()} · {validation.get('test_years', 0)} year(s) · {validation.get('test_win_rate_pct', '—')}% win",
        f"• Expected window: {cycle.get('anchor_date', 'date pending')} onwards · {cycle.get('window_sessions', 15)} trading sessions",
        "• Seasonality, Daily and Weekly alignment confirmed",
        f"• Market regime: {str(regime.get('overall') or 'UNAVAILABLE').title()} · historical range: {str(risk.get('status') or 'UNAVAILABLE').title()}",
        "",
        "Market participation",
        f"• OBV: {obv.get('trend', 'Unavailable').title()} · divergence: {obv.get('divergence', 'NONE').title()}",
        f"• Volume: {volume.get('vs_own_20d', '—')}× 20D average",
        f"• Delivery: {delivery.get('trend', 'Unavailable').title()} · 5D {delivery.get('avg_5d_pct', '—')}% / 20D {delivery.get('avg_20d_pct', '—')}%",
        f"• Pre-cycle delivery: {pre_cycle_delivery.get('signal', 'Unavailable').title()} · 5D {pre_cycle_delivery.get('five_vs_20d', '—')}× / 15D {pre_cycle_delivery.get('fifteen_vs_20d', '—')}× own 20D",
        f"• Price reaction: {reaction.get('label', 'Unavailable').title()}",
        "",
        f"Data as of: {as_of.isoformat()}",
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
                    f"{next_month.strftime('%B')} GCD Calendar",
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
            _compose_gcd_digest("Upcoming GCD Cycles", upcoming[:12], as_of, "These qualifying cycles are approaching. Add them to your review list; this is not an entry signal."),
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
            _compose_gcd_digest("GCD Focus Window", focus[:12], as_of, "These cycles are close and their seasonal and technical confirmation is aligned. Review the live chart before any decision."),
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
