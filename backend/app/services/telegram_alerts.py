"""Safe, explicit message composition and delivery for JOVADO Telegram alerts.

Research ideas may be shared with a family group only after the user explicitly
presses send.  Personal portfolio events deliberately do not use this module
yet: they need their own private-only event wiring and can never fall through
to a group recipient by accident.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable
from uuid import uuid4

from sqlalchemy.orm import Session

from app.db.models.telegram import TelegramDelivery, TelegramRecipient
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
