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
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.models.gcd_cycle_radar import GcdCycleRadarCandidate
from app.db.models.telegram import TelegramAlertPolicy, TelegramDelivery, TelegramRecipient
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.engines.research.sector_stock_action_desk import get_sector_stock_action_desk
from app.services.market_data_freshness import INDIA_TIME, market_source_freshness
from app.services.market_reports import latest_market_report
from app.services.telegram_bot import TelegramBotClient, TelegramBotError, TelegramDeliveryUncertain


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
MARKET_PULSE_POLICY_KEY = "MARKET_PULSE_DAILY"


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
            "monthly_plan": "10 calendar days before the target month, then an updated plan on the 1st; pending-data catch-up and separate deduplication.",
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


def get_or_create_market_pulse_policy(db: Session) -> TelegramAlertPolicy:
    """Create the approved daily Market Pulse+ delivery policy.

    This is deliberately separate from GCD and Seasonality.  It carries
    current market context only; it cannot change a historical GCD or
    Seasonality result.
    """
    policy = db.get(TelegramAlertPolicy, MARKET_PULSE_POLICY_KEY)
    if policy is None:
        policy = TelegramAlertPolicy(
            policy_key=MARKET_PULSE_POLICY_KEY,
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
        "TradON • Research candidate",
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
    lines = [f"🗓️ TradON • {title}", "", intro, ""]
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
        "TradON • High-Conviction GCD Research",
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
    db: Session, token: str, policy: TelegramAlertPolicy, *, event_key: str, category: str, message: str,
    recipient_ids: set[str] | None = None, photo: bytes | None = None, album: tuple[bytes, ...] = (),
    document: tuple[str, bytes] | None = None,
) -> dict[str, int]:
    if sum((photo is not None, bool(album), document is not None)) > 1:
        raise ValueError("Only one Telegram media format can be delivered per event")
    recipients = _eligible_recipients(db, policy)
    if recipient_ids is not None:
        recipients = [r for r in recipients if r.recipient_id in recipient_ids]
    if not recipients:
        return {"sent": 0, "skipped": 0, "failed": 0}
    client = TelegramBotClient(token)
    sent = skipped = failed = 0
    for recipient in recipients:
        attempt = pg_insert(TelegramDelivery).values(
            delivery_id=f"tgd_{uuid4().hex}", event_key=event_key,
            recipient_id=recipient.recipient_id, category=category,
            message_preview=message, status="SENDING",
            attempted_at=datetime.now(timezone.utc),
        )
        claim = attempt.on_conflict_do_update(
            constraint="uq_telegram_delivery_event_recipient",
            set_={
                "category": attempt.excluded.category,
                "message_preview": attempt.excluded.message_preview,
                "status": "SENDING",
                "error_message": None,
                "attempted_at": attempt.excluded.attempted_at,
            },
            where=TelegramDelivery.status.in_(("QUEUED", "FAILED")),
        ).returning(TelegramDelivery.delivery_id)
        delivery_id = db.scalar(claim)
        chat_id = recipient.chat_id
        db.commit()
        if delivery_id is None:
            skipped += 1
            continue
        # A crash after claiming leaves SENDING visible for review. Resending
        # automatically would risk a duplicate when the provider accepted it.
        delivery = db.get(TelegramDelivery, delivery_id)
        if delivery is None:
            skipped += 1
            continue
        try:
            if document is not None:
                filename, contents = document
                delivery.provider_message_id = client.send_document(recipient.chat_id, contents, filename, message)
            elif album:
                delivery.provider_message_id = client.send_photo_album(recipient.chat_id, album, message)
            elif photo is not None:
                delivery.provider_message_id = client.send_photo(recipient.chat_id, photo, message)
            else:
                delivery.provider_message_id = client.send_message(recipient.chat_id, message)
            delivery.status = "SENT"
            delivery.delivered_at = datetime.now(timezone.utc)
            sent += 1
        except TelegramBotError as exc:
            delivery.status = "UNKNOWN" if isinstance(exc, TelegramDeliveryUncertain) else "FAILED"
            delivery.error_message = str(exc)
            failed += 1
        db.commit()
    return {"sent": sent, "skipped": skipped, "failed": failed}


def _market_sector_label(value: object | None) -> str:
    """Keep the Telegram sector names short without creating a second map."""
    label = str(value or "Sector unavailable").strip()
    return label[6:] if label.lower().startswith("nifty ") else label


def _market_pct(value: object | None) -> str:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return "—"
    return f"{numeric:+.2f}%"


def _market_row_groups(report: dict, action_desk: dict) -> tuple[list[dict], list[dict]]:
    """Join report sectors to their existing constituent review rows in memory.

    The report owns sector ranking and the Action Desk owns stock evidence.
    This avoids persisting the same data twice merely for Telegram.
    """
    rows = list(action_desk.get("rows") or []) if isinstance(action_desk, dict) else []

    def groups(side: str, sectors: object) -> list[dict]:
        selected: list[dict] = []
        for sector in list(sectors or [])[:3]:
            if not isinstance(sector, dict):
                continue
            index_name = str(sector.get("index_name") or "")
            stock_rows = [
                row for row in rows
                if row.get("side") == side and str(row.get("sector") or "") == index_name
            ][:2]
            selected.append({"sector": sector, "stocks": stock_rows})
        return selected

    return groups("BULLISH", report.get("primary_leaders")), groups("BEARISH", report.get("primary_laggards"))


def _market_mood(leaders: list[dict], laggards: list[dict]) -> tuple[str, str]:
    positive = len([item for item in leaders if float(item.get("sector", {}).get("outperformance_pct") or 0) > 0])
    negative = len([item for item in laggards if float(item.get("sector", {}).get("outperformance_pct") or 0) < 0])
    if positive >= 3 and negative <= 1:
        return "🟢 Constructive", "Leadership is broad enough to prioritise strong sectors for chart review."
    if positive and negative:
        return "🟡 Selective", "Strength is concentrated. Review leaders first and keep weak sectors on caution."
    if negative:
        return "🔴 Defensive", "Weak-sector pressure is dominant; keep new research selective."
    return "⚪ Building", "Sector leadership is still building from the completed local data."


def _compose_market_pulse_map(
    report: dict,
    leaders: list[dict],
    laggards: list[dict],
    as_of: date,
    *,
    morning_date: date | None = None,
) -> str:
    mood, guidance = _market_mood(leaders, laggards)
    title = "Morning Market Pulse+" if morning_date else "Market Pulse+"
    title_date = morning_date or as_of
    lines = [
        f"📊 TradON • {title} · {_telegram_date(title_date)}",
        "",
        f"🟢 Data verified: {_telegram_date(as_of)} close · {report.get('basis', {}).get('primary_window_days', 20)}D sector map",
        f"{mood} MARKET MOOD",
        guidance,
        "",
        "🟢 LEADING SECTORS · vs Nifty",
    ]
    if leaders:
        for rank, group in enumerate(leaders, start=1):
            sector = group["sector"]
            names = " · ".join(str(row.get("symbol")) for row in group["stocks"] if row.get("symbol"))
            line = f"{rank}. {_market_sector_label(sector.get('index_name'))} · {_market_pct(sector.get('outperformance_pct'))}"
            lines.append(line)
            lines.append(f"   {names}" if names else "   Stock review list is still building for this sector.")
    else:
        lines.append("No positive sector leadership is confirmed in the completed local data.")

    lines.extend(["", "🔴 WEAK SECTORS · vs Nifty"])
    if laggards:
        for rank, group in enumerate(laggards, start=1):
            sector = group["sector"]
            names = " · ".join(str(row.get("symbol")) for row in group["stocks"] if row.get("symbol"))
            line = f"{rank}. {_market_sector_label(sector.get('index_name'))} · {_market_pct(sector.get('outperformance_pct'))}"
            lines.append(line)
            lines.append(f"   {names}" if names else "   Stock review list is still building for this sector.")
    else:
        lines.append("No weak sector is confirmed in the completed local data.")

    lines.extend([
        "",
        "Weak-sector names are caution context, not short calls.",
        "Research context only — review the live chart and your own risk before acting.",
    ])
    return "\n".join(lines)


def _compose_market_research_queue(
    leaders: list[dict],
    laggards: list[dict],
    as_of: date,
    *,
    morning_date: date | None = None,
) -> str:
    """Make the second daily message a short stock review queue, never a trade list."""
    seen = set()
    def unique_rows(groups, limit):
        rows = []
        for group in groups:
            for row in group['stocks']:
                if row.get('symbol') not in seen and len(rows) < limit:
                    seen.add(row.get('symbol'))
                    rows.append(row)
        return rows
    bullish_rows = unique_rows(leaders, 4)
    bearish_rows = unique_rows(laggards, 2)
    lines = [
        f"🎯 TradON • Today's Research Queue · {_telegram_date(morning_date or as_of)}",
        f"Verified close: {_telegram_date(as_of)}",
        "",
        "🟢 REVIEW INSIDE LEADING SECTORS",
    ]
    if bullish_rows:
        for rank, row in enumerate(bullish_rows, start=1):
            lines.extend([
                f"{rank}. {row.get('symbol', 'SYMBOL')} · {_market_sector_label(row.get('sector'))}",
                f"   vs Nifty {_market_pct(row.get('vs_nifty_pct'))} · vs sector {_market_pct(row.get('vs_sector_pct'))}",
            ])
    else:
        lines.append("No confirmed leading-sector stock rows are ready yet.")

    lines.extend(["", "🔴 WEAK-SECTOR CAUTION"])
    if bearish_rows:
        for row in bearish_rows:
            lines.append(
                f"• {row.get('symbol', 'SYMBOL')} · {_market_sector_label(row.get('sector'))} · vs Nifty {_market_pct(row.get('vs_nifty_pct'))}"
            )
    else:
        lines.append("No confirmed weak-sector stock rows are ready yet.")

    lines.extend([
        "",
        "Next: open the stock chart/Research page before any decision.",
        "Flow Watch below shows delivery, OBV, volume and liquidity evidence.",
        "Research queue only — not an automatic buy, sell or short call.",
    ])
    return "\n".join(lines)


def _dispatch_market_pulse_for_completed_data(
    db: Session,
    token: str,
    policy: TelegramAlertPolicy,
    as_of: date,
    *,
    event_key_prefix: str,
    morning_date: date | None = None,
) -> dict[str, object]:
    report = latest_market_report("DAILY")
    if not report or report.get("status") not in {"COMPLETED", "PARTIAL"}:
        return {"status": "SKIPPED", "reason": "No completed daily market report is available."}
    try:
        report_date = date.fromisoformat(str(report.get("market_date") or ""))
    except ValueError:
        return {"status": "SKIPPED", "reason": "The latest daily market report has no valid market date."}
    if report_date != as_of:
        return {
            "status": "SKIPPED",
            "reason": f"The latest market report is for {report_date.isoformat()}, not the fresh {as_of.isoformat()} session.",
        }

    from app.services.telegram_research_workflow import market_stock_rows
    action_desk = market_stock_rows(db, report, as_of)
    leaders, laggards = _market_row_groups(report, action_desk)
    from app.services.telegram_research_workflow import index_overview, daily_flow_sections
    overview = _compose_market_pulse_map(report, leaders, laggards, as_of, morning_date=morning_date)
    overview += "\n\n" + index_overview(db, as_of)
    queue = _compose_market_research_queue(leaders, laggards, as_of, morning_date=morning_date)
    queue_names = {r.get('symbol') for group in leaders + laggards for r in group['stocks']}
    queue += "\n\n" + "\n\n".join(daily_flow_sections(as_of, exclude_symbols=queue_names, max_names=2))
    events = [
        ("MARKET_PULSE_MAP", overview),
        ("MARKET_PULSE_QUEUE", queue),
    ]
    outcomes: list[dict[str, object]] = []
    for part, (category, message) in enumerate(events, start=1):
        outcome = _deliver_event(
            db,
            token,
            policy,
            event_key=f"{event_key_prefix}:{part}",
            category=category,
            message=message,
        )
        outcomes.append({"part": part, "category": category, **outcome})
    return {
        "status": "READY",
        "market_date": report_date.isoformat(),
        "leaders": len(leaders),
        "laggards": len(laggards),
        "events": outcomes,
    }


def dispatch_daily_market_pulse(db: Session, token: str | None, as_of: date) -> dict[str, object]:
    """Compatibility entry point for a manually requested completed-day Pulse."""
    policy = get_or_create_market_pulse_policy(db)
    if not policy.enabled:
        return {"status": "DISABLED", "reason": "Daily Market Pulse+ is paused."}
    if not token:
        return {"status": "SKIPPED", "reason": "Telegram bot token is not configured."}
    return _dispatch_market_pulse_for_completed_data(
        db, token, policy, as_of, event_key_prefix=f"market-pulse:{as_of.isoformat()}"
    )


def _is_nse_market_day(day: date) -> bool:
    try:
        return build_nse_capital_market_calendar(day.year).session_for(day) is not None
    except ValueError:
        # The explicit calendar is always preferred.  Keep the morning
        # heartbeat usable in a newly started calendar year until its official
        # manifest is installed, without guessing a holiday-specific session.
        return day.weekday() < 5


def _compose_market_pulse_stale_status(freshness: dict, sent_on: date) -> str:
    latest = freshness.get("latest_price_date") or "No confirmed local close"
    expected = freshness.get("expected_market_date") or "Unavailable"
    reason = freshness.get("reason") or "The latest completed session is not yet verified locally."
    return "\n".join([
        f"⚠️ TradON • Morning Data Status · {_telegram_date(sent_on)}",
        "",
        "No change in confirmed market data.",
        "",
        f"Last verified data: {_telegram_date(latest)}",
        f"Expected completed session: {_telegram_date(expected)}",
        f"Reason: {reason}",
        "",
        "Use the last confirmed Market Pulse as reference. TradON will retry the data refresh automatically after market, from 18:45 IST.",
        "Status message only — no fresh sector or stock list is shown until the source is verified.",
    ])


def dispatch_morning_market_pulse(
    db: Session,
    token: str | None,
    *,
    now: datetime | None = None,
) -> dict[str, object]:
    """Deliver the user-approved 8:45 AM Market Pulse+ or an honest stale notice.

    Fresh completed market data generates one teal photo. Pending source data
    still uses a short status so stale values never appear as verified.
    """
    local_now = (now or datetime.now(INDIA_TIME)).astimezone(INDIA_TIME)
    sent_on = local_now.date()
    if not _is_nse_market_day(sent_on):
        return {"status": "SKIPPED", "reason": "NSE capital market is closed today."}

    policy = get_or_create_market_pulse_policy(db)
    if not policy.enabled:
        return {"status": "DISABLED", "reason": "Daily Market Pulse+ is paused."}
    if not token:
        return {"status": "SKIPPED", "reason": "Telegram bot token is not configured."}

    freshness = market_source_freshness(local_now)
    if not freshness.get("fresh") or not freshness.get("latest_price_date"):
        outcome = _deliver_event(
            db,
            token,
            policy,
            event_key=f"market-pulse-morning:{sent_on.isoformat()}:status",
            category="MARKET_PULSE_STALE_STATUS",
            message=_compose_market_pulse_stale_status(freshness, sent_on),
        )
        return {"status": "STALE_STATUS_SENT", "freshness": freshness, "events": [outcome]}

    as_of = date.fromisoformat(str(freshness["latest_price_date"]))
    report = latest_market_report("DAILY")
    if (
        not report or report.get("status") not in {"COMPLETED", "PARTIAL"}
        or str(report.get("market_date")) != as_of.isoformat()
    ):
        pending = {**freshness, "reason": "The derived sector report is unavailable for the verified close."}
        outcome = _deliver_event(
            db, token, policy,
            event_key=f"market-pulse-morning:{sent_on.isoformat()}:status",
            category="MARKET_PULSE_STALE_STATUS",
            message=_compose_market_pulse_stale_status(pending, sent_on),
        )
        return {"status": "STALE_STATUS_SENT", "freshness": pending, "events": [outcome]}

    from app.services.morning_brief_data import build_morning_brief
    from app.services.morning_brief_intraday_preview import project_preview_data
    from app.services.planning_report_images import render_planning_morning

    data = project_preview_data(db, build_morning_brief(db, as_of, local_now, report), local_now)
    photo = render_planning_morning(data, data.get("generated_at") or local_now)
    caption = (f"TradON · Morning market brief · {sent_on:%d-%m-%Y}\nNSE data: {as_of:%d-%m-%Y} close\n"
               "1D / 5D / 10D / 15D / 20D vs Nifty · planning summary · not a live-sector verdict")
    outcome = _deliver_event(
        db, token, policy, event_key=f"market-pulse-morning:{sent_on.isoformat()}:brief",
        category="MARKET_PULSE_MAP", message=caption, photo=photo,
    )
    return {"status": "READY", "market_date": as_of.isoformat(), "format": "photo", "events": [outcome]}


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
    digest_categories = {"GCD_UPCOMING", "GCD_FOCUS"}
    digest_events = [event for event in events if event[1] in digest_categories]
    if digest_events:
        from app.services.gcd_digest_image import render_gcd_digest

        from app.services.gcd_digest_changes import compare_digest
        from app.services.telegram_intraday_monitor import load_state, save_state

        scope = f"gcd-digest-preview:{as_of.isoformat()}"
        saved = load_state(db, scope)
        if not saved:
            previous = load_state(db, "gcd-digest-delivered")
            quick_rows = upcoming[:12] if any(e[1]=="GCD_UPCOMING" for e in digest_events) else []
            focus_rows = focus[:12] if any(e[1]=="GCD_FOCUS" for e in digest_events) else []
            lists, baseline = compare_digest(quick_rows, focus_rows, previous or None, as_of)
            saved = {"lists":lists,"baseline":baseline}
            save_state(db, scope, saved)
        pages = ()
        for category, title, selected, is_focus in (
            ("GCD_FOCUS", "GCD Focus Digest", saved["lists"]["focus"], True),
            ("GCD_UPCOMING", "GCD Quick Digest", saved["lists"]["quick"], False),
        ):
            event = next((event for event in digest_events if event[1] == category), None)
            if event:
                pages += render_gcd_digest(title, selected, as_of, focus=is_focus)
        outcome = _deliver_event(
            db, token, policy, event_key=f"gcd-digest-album:{as_of.isoformat()}",
            category="GCD_DIGEST_ALBUM", message=f"TradON · GCD Digests\nData as of: {_telegram_date(as_of)}",
            **({"album": pages} if len(pages)>1 else {"photo": pages[0]}),
        )
        if not outcome["failed"] and outcome["sent"]+outcome["skipped"]>0:
            save_state(db, "gcd-digest-delivered", saved["baseline"])
        outcomes.append({"category": "GCD_DIGEST_ALBUM", **outcome})
    for event_key, category, message in events:
        if category in digest_categories:
            continue
        if category=='GCD_ACTIVE_PRIORITY':
            from app.services.research_alert_image import frozen_alert
            saved,pages=frozen_alert(db,event_key,message,'GCD Active Priority',f'Data as of {_telegram_date(as_of)}',theme='gcd')
            outcome=_deliver_event(db,token,policy,event_key=event_key,category=category,message=f"TradON · GCD Active Priority\n{saved['message'].splitlines()[1]}\n{saved['subtitle']}\nFull cycle, validation and participation evidence in the image. Research watch only.",**({'photo':pages[0]} if len(pages)==1 else {'album':pages}))
        else:
            outcome = _deliver_event(db, token, policy, event_key=event_key, category=category, message=message)
        outcomes.append({"category": category, **outcome})
    return {"status": "READY", "events": outcomes, "eligible_candidates": len(candidates)}


def dispatch_seasonality_monthly_plan(db: Session, token: str | None, as_of: date, *, now: datetime | None = None) -> dict[str, object]:
    """Ten-calendar-day early watch and a fresh month-start plan, independently frozen."""
    policy=get_or_create_seasonality_policy(db)
    if not policy.enabled or not policy.monthly_plan_enabled:return {'status':'DISABLED','reason':'Monthly seasonality is paused.'}
    if not token:return {'status':'SKIPPED','reason':'Telegram bot token is not configured.'}
    from app.services.market_data_freshness import INDIA_TIME,latest_completed_market_date
    from app.services.seasonality_tracking import dispatch_tracking
    from app.services.monthly_seasonality_plan import due_plans,stored_plan
    from app.services.planner_media import deliver_planner
    current=now.astimezone(INDIA_TIME) if now else datetime.now(INDIA_TIME)
    expected,issue=latest_completed_market_date(current)
    if issue or expected!=as_of:return {'status':'DATA_PENDING','reason':issue or 'Latest completed NSE session data is pending.','expected':str(expected),'available':str(as_of)}
    tracking=dispatch_tracking(db,token,policy,as_of)
    slots=due_plans(current.date()) if (current.hour,current.minute)>=(21,20) else [];events=[]
    for slot in slots:
        target=slot['target'];phase=slot['phase'];report=stored_plan(db,target,as_of,phase=phase)
        label='Early Watch (10-day preparation)' if phase=='early' else 'Month-start Updated Plan'
        key=f'seasonality-monthly-phase:{phase}:{target:%Y-%m}'
        legacy=(key+':',)
        if phase=='early':legacy+=tuple(f'{prefix}:{target:%Y-%m}:' for prefix in ('seasonality-monthly-continuity','seasonality-monthly-direction','seasonality-monthly-focus','seasonality-monthly-shortlist','seasonality-monthly-mint','seasonality-monthly-plan','seasonality-monthly-media'))
        messages=[f"Mint Fresh | {phase} | For {target:%B %Y} | As of {report['as_of']} | Eligible {report['counts']['eligible']}"]
        outcome=deliver_planner(db,token,policy,messages=messages,title='Monthly Seasonality Plan',subtitle=f"Report for {target:%B %Y} | {label} | Data as of {_telegram_date(report['as_of'])}",key=key,category='SEASONALITY_MONTHLY_PLAN',legacy_prefix=legacy,images=True,monthly_report=report,send_pdf=False)
        events.append({'phase':phase,'target_month':str(target),'scheduled_date':str(slot['due']),**outcome})
    return {'status':'READY','events':events,'tracking':tracking,'reason':'No monthly plan due.' if not slots else 'Due phases evaluated.'}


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
        f"📈 TradON • {target_month.strftime('%B')} Seasonality Planner",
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
