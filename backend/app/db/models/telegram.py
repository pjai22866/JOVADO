"""Local persistence for Telegram recipients and auditable deliveries.

The bot token deliberately does not live in this database.  It remains in
the local ``backend/.env`` file and is only read by the backend process.
"""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TelegramWatchlistState(Base):
    """Last reviewed evidence, not a second copy of historical prices."""
    __tablename__ = 'telegram_watchlist_state'
    __table_args__ = {'schema': 'india'}
    symbol: Mapped[str] = mapped_column(ForeignKey('india.manual_watchlist_items.symbol', ondelete='CASCADE'), primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)


class TelegramRecipient(Base):
    __tablename__ = "telegram_recipients"
    __table_args__ = (
        UniqueConstraint("chat_id", name="uq_telegram_recipient_chat"),
        {"schema": "india"},
    )

    recipient_id: Mapped[str] = mapped_column(String, primary_key=True)
    label: Mapped[str] = mapped_column(String, nullable=False)
    chat_id: Mapped[str] = mapped_column(String, nullable=False)
    recipient_type: Mapped[str] = mapped_column(String, nullable=False, server_default="PERSONAL")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    subscriptions: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TelegramDelivery(Base):
    __tablename__ = "telegram_deliveries"
    __table_args__ = (
        UniqueConstraint("event_key", "recipient_id", name="uq_telegram_delivery_event_recipient"),
        Index("ix_telegram_deliveries_created", "created_at"),
        {"schema": "india"},
    )

    delivery_id: Mapped[str] = mapped_column(String, primary_key=True)
    event_key: Mapped[str] = mapped_column(String, nullable=False)
    recipient_id: Mapped[str] = mapped_column(
        ForeignKey("india.telegram_recipients.recipient_id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String, nullable=False)
    message_preview: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, server_default="QUEUED")
    provider_message_id: Mapped[str | None] = mapped_column(String)
    error_message: Mapped[str | None] = mapped_column(Text)
    attempted_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class TelegramAlertPolicy(Base):
    """One explicit local switchboard for safe automatic research alerts.

    The default is deliberately off.  Automatic delivery can only be enabled
    after the user has reviewed the rules in JOVADO; portfolio and position
    events do not belong to this policy.
    """

    __tablename__ = "telegram_alert_policies"
    __table_args__ = {"schema": "india"}

    policy_key: Mapped[str] = mapped_column(String, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    personal_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    group_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    monthly_plan_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    upcoming_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    focus_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    active_priority_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TelegramBotCursor(Base):
    """Durable checkpoint for Telegram command updates.

    The lightweight local command worker exits after one poll.  Saving the
    most recent update id means a relaunch never repeats an old command or
    sends duplicate research replies.
    """

    __tablename__ = "telegram_bot_cursors"
    __table_args__ = {"schema": "india"}

    cursor_key: Mapped[str] = mapped_column(String, primary_key=True)
    last_update_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TelegramCommandSession(Base):
    """The opt-in command mode for one verified Telegram user.

    A session is keyed by the Telegram sender id. In a personal chat it points
    to that private recipient; in a family group it can point to the group
    while Telegram delivers the menu and results only to the requesting member
    through member-only (ephemeral) group messages.
    """

    __tablename__ = "telegram_command_sessions"
    __table_args__ = {"schema": "india"}

    telegram_user_id: Mapped[str] = mapped_column(String, primary_key=True)
    recipient_id: Mapped[str] = mapped_column(
        ForeignKey("india.telegram_recipients.recipient_id", ondelete="CASCADE"), nullable=False
    )
    mode: Mapped[str | None] = mapped_column(String)
    last_symbol: Mapped[str | None] = mapped_column(String)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TelegramGroupCommandSession(Base):
    """A short-lived research mode for one person inside one family group.

    The mode remembers that a member has asked for GCD without ever storing a
    research result in the group. The result itself is released only through a
    Telegram callback alert after the same member taps a button.
    """

    __tablename__ = "telegram_group_command_sessions"
    __table_args__ = {"schema": "india"}

    telegram_user_id: Mapped[str] = mapped_column(String, primary_key=True)
    group_chat_id: Mapped[str] = mapped_column(String, primary_key=True)
    mode: Mapped[str | None] = mapped_column(String)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TelegramPrivateResearchQuery(Base):
    """A time-limited, member-bound private result requested from a group."""

    __tablename__ = "telegram_private_research_queries"
    __table_args__ = (
        Index("ix_telegram_private_research_queries_expiry", "expires_at"),
        {"schema": "india"},
    )

    query_id: Mapped[str] = mapped_column(String, primary_key=True)
    telegram_user_id: Mapped[str] = mapped_column(String, nullable=False)
    group_chat_id: Mapped[str] = mapped_column(String, nullable=False)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
