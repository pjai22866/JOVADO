"""Local-first Telegram notification setup and explicit test delivery."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from re import compile as re_compile
from tempfile import NamedTemporaryFile
from uuid import uuid4
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, SecretStr, field_validator
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.config import BACKEND_ENV_FILE, settings
from app.db.base import get_db
from app.db.models.telegram import TelegramAlertPolicy, TelegramDelivery, TelegramRecipient
from app.services.telegram_bot import TelegramBotClient, TelegramBotError
from app.services.telegram_gcd_queries import TELEGRAM_COMMANDS, poll_gcd_commands
from app.services.telegram_alerts import (
    GCD_POLICY_KEY,
    ResearchAlert,
    deliver_manual_research_alert,
    gcd_policy_payload,
    get_or_create_gcd_policy,
)


router = APIRouter(prefix="/api/notifications", tags=["notifications"])

DEFAULT_SUBSCRIPTIONS = {
    "scanner_results": True,
    "cycle_radar": True,
    "trade_gate": True,
    "position_updates": True,
}
CHAT_ID_PATTERN = re_compile(r"^-?\d{3,20}$")
TOKEN_LINE = re_compile(r"^TELEGRAM_BOT_TOKEN=.*$", flags=0)


class BotTokenRequest(BaseModel):
    bot_token: str = Field(min_length=10, max_length=256)

    @field_validator("bot_token")
    @classmethod
    def valid_token_shape(cls, value: str) -> str:
        token = value.strip()
        if ":" not in token:
            raise ValueError("Enter the bot token supplied by BotFather.")
        return token


class RecipientRequest(BaseModel):
    label: str = Field(min_length=1, max_length=64)
    chat_id: str = Field(min_length=3, max_length=20)
    recipient_type: str = "PERSONAL"
    enabled: bool = True
    subscriptions: dict[str, bool] = Field(default_factory=lambda: DEFAULT_SUBSCRIPTIONS.copy())

    @field_validator("chat_id")
    @classmethod
    def valid_chat_id(cls, value: str) -> str:
        chat_id = value.strip()
        if not CHAT_ID_PATTERN.fullmatch(chat_id):
            raise ValueError("Telegram chat ID must be a number. Group IDs may begin with a minus sign.")
        return chat_id

    @field_validator("recipient_type")
    @classmethod
    def valid_recipient_type(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in {"PERSONAL", "GROUP"}:
            raise ValueError("Recipient type must be PERSONAL or GROUP.")
        return normalized


class RecipientPatchRequest(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=64)
    enabled: bool | None = None
    subscriptions: dict[str, bool] | None = None


class GcdAlertPolicyRequest(BaseModel):
    enabled: bool
    personal_enabled: bool = True
    group_enabled: bool = True
    monthly_plan_enabled: bool = True
    upcoming_enabled: bool = True
    focus_enabled: bool = True
    active_priority_enabled: bool = True


class TestMessageRequest(BaseModel):
    recipient_id: str = Field(min_length=1, max_length=80)


class ResearchAlertRequest(BaseModel):
    """A deliberately family-safe stock research message.

    The API does not expose quantity, capital, P&L, booked profit or any other
    private portfolio field.  Those belong to the private-only notification
    stream that will be wired separately.
    """
    symbol: str = Field(min_length=1, max_length=32)
    status: str = Field(min_length=1, max_length=48)
    sources: str = Field(min_length=1, max_length=180)
    reason: str = Field(min_length=1, max_length=420)
    review_zone: str | None = Field(default=None, max_length=140)
    invalidation: str | None = Field(default=None, max_length=140)
    context: str | None = Field(default=None, max_length=280)
    as_of: str | None = Field(default=None, max_length=64)
    recipient_types: list[str] = Field(default_factory=lambda: ["PERSONAL", "GROUP"], min_length=1, max_length=2)

    @field_validator("symbol")
    @classmethod
    def normalise_symbol(cls, value: str) -> str:
        symbol = value.strip().upper()
        if not re_compile(r"^[A-Z0-9&._-]{1,32}$").fullmatch(symbol):
            raise ValueError("Use a valid stock symbol.")
        return symbol

    @field_validator("recipient_types")
    @classmethod
    def validate_recipient_types(cls, values: list[str]) -> list[str]:
        normalised = sorted({value.strip().upper() for value in values})
        if not normalised or any(value not in {"PERSONAL", "GROUP"} for value in normalised):
            raise ValueError("Choose Personal, Family group, or both.")
        return normalised


def _token() -> str | None:
    secret = settings.telegram_bot_token
    return secret.get_secret_value().strip() if secret else None


def _recipient_payload(recipient: TelegramRecipient) -> dict[str, object]:
    return {
        "recipient_id": recipient.recipient_id,
        "label": recipient.label,
        "chat_id": recipient.chat_id,
        "recipient_type": recipient.recipient_type,
        "enabled": recipient.enabled,
        "subscriptions": recipient.subscriptions or {},
        "created_at": recipient.created_at.isoformat() if recipient.created_at else None,
    }


def _delivery_payload(delivery: TelegramDelivery) -> dict[str, object]:
    return {
        "delivery_id": delivery.delivery_id,
        "recipient_id": delivery.recipient_id,
        "category": delivery.category,
        "status": delivery.status,
        "message_preview": delivery.message_preview,
        "error_message": delivery.error_message,
        "created_at": delivery.created_at.isoformat() if delivery.created_at else None,
    }


def _save_bot_token_locally(token: str) -> None:
    """Atomically upsert the local token without ever returning it to a client."""
    path = Path(BACKEND_ENV_FILE)
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    lines = existing.splitlines()
    replacement = f"TELEGRAM_BOT_TOKEN={token}"
    found = False
    rewritten: list[str] = []
    for line in lines:
        if TOKEN_LINE.fullmatch(line):
            rewritten.append(replacement)
            found = True
        else:
            rewritten.append(line)
    if not found:
        if rewritten and rewritten[-1] != "":
            rewritten.append("")
        rewritten.append(replacement)

    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as staged:
        staged.write("\n".join(rewritten).rstrip("\n") + "\n")
        staged_path = Path(staged.name)
    os.chmod(staged_path, 0o600)
    staged_path.replace(path)
    os.chmod(path, 0o600)


@router.get("/telegram")
def telegram_status(db: Session = Depends(get_db)):
    recipients = db.scalars(select(TelegramRecipient).order_by(TelegramRecipient.created_at.asc())).all()
    deliveries = db.scalars(select(TelegramDelivery).order_by(desc(TelegramDelivery.created_at)).limit(12)).all()
    configured = bool(_token())
    gcd_policy = db.get(TelegramAlertPolicy, GCD_POLICY_KEY)
    automatic_alerts_enabled = bool(gcd_policy and gcd_policy.enabled)
    return {
        "configured": configured,
        "mode": "GCD_AUTOMATION" if automatic_alerts_enabled else "MANUAL_TEST_ONLY",
        "automatic_alerts_enabled": automatic_alerts_enabled,
        "gcd_policy": gcd_policy_payload(gcd_policy),
        "research_schedule": {
            "timezone": "Asia/Kolkata",
            "market_pulse": "NSE market days 08:45; fresh overview + queue, or a dated pending-data status",
            "gcd_weekend": "Saturday 09:00; next 14 calendar days",
            "seasonality": "Once from the 25th through month-end, after verified daily refresh",
            "watchlist": "After verified daily refresh; changes only, personal recipients only",
            "support_resistance": "Excluded pending module review",
        },
        "routing_policy": {
            "family_group": {
                "mode": "GENERAL_RESEARCH_ONLY",
                "allows": ["Market overview and sector rotation", "GCD and Seasonality research", "completed-day scanner review", "delivery / volume / OBV context"],
                "never_allows": ["portfolio", "quantity", "capital", "actual entries", "position stop loss", "partial exits", "P&L"],
            },
            "personal": {
                "mode": "PRIVATE_CHANNEL",
                "allows": ["research alerts", "future position updates", "future portfolio summaries"],
            },
        },
        "recipients": [_recipient_payload(recipient) for recipient in recipients],
        "recent_deliveries": [_delivery_payload(delivery) for delivery in deliveries],
        "next_step": (
            "Connect your local bot, then add one personal recipient for each separate Telegram account."
            if not configured
            else "Use a test message for each recipient, then enable the reviewed GCD automation only when you are ready."
        ),
    }


@router.get('/telegram/control-center')
def telegram_control_center(db: Session = Depends(get_db)):
    from app.services.telegram_control_center import control_center
    return control_center(db)


@router.get('/daily-desk')
def get_daily_desk(db: Session = Depends(get_db)):
    from app.services.daily_desk import daily_desk
    return daily_desk(db)


@router.put("/telegram/gcd-policy")
def update_gcd_alert_policy(payload: GcdAlertPolicyRequest, db: Session = Depends(get_db)):
    if payload.enabled and not _token():
        raise HTTPException(status_code=409, detail="Connect the Telegram bot before enabling GCD automation.")
    policy = get_or_create_gcd_policy(db)
    for field, value in payload.model_dump().items():
        setattr(policy, field, value)
    db.commit()
    db.refresh(policy)
    return gcd_policy_payload(policy)


@router.post("/telegram/bot-token")
def save_bot_token(payload: BotTokenRequest):
    _save_bot_token_locally(payload.bot_token)
    # Pydantic settings are loaded once during startup. Update only this
    # in-memory backend process too, so the user does not have to restart just
    # to verify the bot or discover chats.
    settings.telegram_bot_token = SecretStr(payload.bot_token)
    return {"configured": True, "message": "Bot token saved locally. It is never shown again in TradON."}


@router.post("/telegram/verify-bot")
def verify_bot():
    token = _token()
    if not token:
        raise HTTPException(status_code=409, detail="Connect the Telegram bot first.")
    try:
        bot = TelegramBotClient(token).get_me()
    except TelegramBotError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"connected": True, "bot_name": bot.get("first_name") or bot.get("username") or "Telegram bot"}


@router.post("/telegram/configure-command-menu")
def configure_telegram_command_menu():
    """Put only the available, privacy-reviewed commands in Telegram's / menu."""
    token = _token()
    if not token:
        raise HTTPException(status_code=409, detail="Connect the Telegram bot first.")
    try:
        TelegramBotClient(token).set_commands(TELEGRAM_COMMANDS)
    except TelegramBotError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"status": "READY", "commands": TELEGRAM_COMMANDS}


@router.post("/telegram/discover-chats")
def discover_chats():
    token = _token()
    if not token:
        raise HTTPException(status_code=409, detail="Connect the Telegram bot first.")
    try:
        chats = TelegramBotClient(token).discover_chats()
    except TelegramBotError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"chats": chats, "note": "Only chats that have sent your bot a message can appear here."}


@router.post("/telegram/process-gcd-commands")
def process_gcd_commands(db: Session = Depends(get_db)):
    """Run one explicit local Telegram GCD command check.

    The local listener normally handles messages as they arrive while JOVADO
    is running. This button is a safe immediate fallback after a fresh launch.
    """
    token = _token()
    if not token:
        raise HTTPException(status_code=409, detail="Connect the Telegram bot first.")
    try:
        return {"status": "READY", **poll_gcd_commands(db, token)}
    except TelegramBotError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/telegram/recipients", status_code=201)
def add_recipient(payload: RecipientRequest, db: Session = Depends(get_db)):
    duplicate = db.scalar(select(TelegramRecipient).where(TelegramRecipient.chat_id == payload.chat_id))
    if duplicate:
        raise HTTPException(status_code=409, detail="This Telegram chat is already in your notification list.")
    recipient = TelegramRecipient(
        recipient_id=f"tg_{uuid4().hex}",
        label=payload.label.strip(),
        chat_id=payload.chat_id,
        recipient_type=payload.recipient_type,
        enabled=payload.enabled,
        subscriptions={**DEFAULT_SUBSCRIPTIONS, **payload.subscriptions},
    )
    db.add(recipient)
    db.commit()
    db.refresh(recipient)
    return _recipient_payload(recipient)


@router.patch("/telegram/recipients/{recipient_id}")
def update_recipient(recipient_id: str, payload: RecipientPatchRequest, db: Session = Depends(get_db)):
    recipient = db.get(TelegramRecipient, recipient_id)
    if not recipient:
        raise HTTPException(status_code=404, detail="Telegram recipient was not found.")
    if payload.label is not None:
        recipient.label = payload.label.strip()
    if payload.enabled is not None:
        recipient.enabled = payload.enabled
    if payload.subscriptions is not None:
        recipient.subscriptions = {**DEFAULT_SUBSCRIPTIONS, **payload.subscriptions}
    db.commit()
    db.refresh(recipient)
    return _recipient_payload(recipient)


@router.post("/telegram/test-message")
def send_test_message(payload: TestMessageRequest, db: Session = Depends(get_db)):
    token = _token()
    if not token:
        raise HTTPException(status_code=409, detail="Connect the Telegram bot first.")
    recipient = db.get(TelegramRecipient, payload.recipient_id)
    if not recipient:
        raise HTTPException(status_code=404, detail="Telegram recipient was not found.")
    if not recipient.enabled:
        raise HTTPException(status_code=409, detail="Enable this recipient before sending a test.")

    message = "TradON Telegram connection confirmed. This is a manual test message; automatic alerts are still off."
    delivery = TelegramDelivery(
        delivery_id=f"tgd_{uuid4().hex}",
        event_key=f"manual-test:{uuid4().hex}",
        recipient_id=recipient.recipient_id,
        category="MANUAL_TEST",
        message_preview=message,
        status="QUEUED",
        attempted_at=datetime.now(timezone.utc),
    )
    db.add(delivery)
    db.flush()
    try:
        delivery.provider_message_id = TelegramBotClient(token).send_message(recipient.chat_id, message)
        delivery.status = "SENT"
        delivery.delivered_at = datetime.now(timezone.utc)
    except TelegramBotError as exc:
        delivery.status = "FAILED"
        delivery.error_message = str(exc)
        db.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    db.commit()
    return {"status": "SENT", "recipient": recipient.label, "delivery": _delivery_payload(delivery)}


@router.post("/telegram/research-alert")
def send_research_alert(payload: ResearchAlertRequest, db: Session = Depends(get_db)):
    """Send an explicitly approved, family-safe research alert.

    There is intentionally no scheduler or scanner hook here. A user action is
    required for every group delivery until a separate high-priority policy is
    approved and implemented.
    """
    token = _token()
    if not token:
        raise HTTPException(status_code=409, detail="Connect the Telegram bot first.")
    result = deliver_manual_research_alert(
        db,
        token,
        ResearchAlert(
            symbol=payload.symbol,
            status=payload.status.strip(),
            sources=payload.sources.strip(),
            reason=payload.reason.strip(),
            review_zone=payload.review_zone.strip() if payload.review_zone and payload.review_zone.strip() else None,
            invalidation=payload.invalidation.strip() if payload.invalidation and payload.invalidation.strip() else None,
            context=payload.context.strip() if payload.context and payload.context.strip() else None,
            as_of=payload.as_of.strip() if payload.as_of and payload.as_of.strip() else None,
        ),
        payload.recipient_types,
    )
    if not result["sent"] and result["failed"]:
        raise HTTPException(status_code=502, detail="Telegram could not deliver this research alert.")
    return result


class MorningBriefSendRequest(BaseModel):
    preview_id: str = Field(pattern=r'^[a-f0-9]{32}$')


@router.post('/telegram/morning-brief/preview')
def preview_morning_brief(db: Session = Depends(get_db)):
    from app.services.morning_brief_preview import create_preview, BriefPreviewError
    try:
        return create_preview(db)
    except BriefPreviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post('/telegram/morning-brief/send')
def send_updated_morning_brief(payload: MorningBriefSendRequest, db: Session = Depends(get_db)):
    from app.services.morning_brief_preview import send_preview, BriefPreviewError
    token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    try:
        return send_preview(db, payload.preview_id, token)
    except BriefPreviewError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/reports")
def list_local_reports():
    from app.services.local_reports import report_catalog
    return {"reports": report_catalog()}


@router.get("/reports/{kind}/{filename}")
def download_local_report(kind: str, filename: str):
    from fastapi.responses import FileResponse
    from app.services.local_reports import report_file
    try: path = report_file(kind, filename)
    except (ValueError, FileNotFoundError): raise HTTPException(status_code=404, detail="Report not available")
    return FileResponse(path, filename=path.name)
