from datetime import datetime

from sqlalchemy import Boolean, String, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UpstoxToken(Base):
    """Daily Upstox access token, one row per user_id, upserted on each
    OAuth login (app/engines/data/upstox/auth.py). Upstox has no refresh
    flow -- every token expires at 3:30 AM IST the following day
    regardless of issue time, so expires_at is computed at save time and
    get_active_token() treats a past expires_at as "must re-login"."""

    __tablename__ = "upstox_tokens"
    __table_args__ = {"schema": "india"}

    user_id: Mapped[str] = mapped_column(String, primary_key=True)
    access_token: Mapped[str] = mapped_column(String, nullable=False)
    extended_token: Mapped[str | None] = mapped_column(String)
    email: Mapped[str | None] = mapped_column(String)
    broker: Mapped[str | None] = mapped_column(String)
    user_name: Mapped[str | None] = mapped_column(String)
    exchanges: Mapped[list | None] = mapped_column(JSONB)
    products: Mapped[list | None] = mapped_column(JSONB)
    order_types: Mapped[list | None] = mapped_column(JSONB)
    is_active: Mapped[bool | None] = mapped_column(Boolean)

    obtained_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
