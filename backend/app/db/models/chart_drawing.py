import uuid
from datetime import datetime

from sqlalchemy import Index, String, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ChartDrawing(Base):
    """One row per user-placed drawing (trendline, horizontal line,
    rectangle, Fib retracement) on a lightweight-charts instance. Built
    on lightweight-charts' own Plugins/Primitives API (native, no
    third-party drawing library -- see the evaluation this was scoped
    from: deepentropy/lightweight-charts-drawing had an unresolved
    LICENSE gap and a reproducible "can't move a placed drawing" bug).

    No user_id -- Quantora has no multi-user auth (confirmed: only
    upstox_tokens.user_id exists, and that's the Upstox broker account,
    not an app user). Single-user app, same as every other per-symbol
    cache table here.

    chart_context records where a drawing was created. Visibility is
    canonical by normalized symbol + timeframe, so the same drawing is
    available from Research, Trend and Chart Intelligence."""

    __tablename__ = "chart_drawings"
    __table_args__ = (
        Index("ix_chart_drawings_lookup", "symbol", "timeframe"),
        {"schema": "india"},
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    timeframe: Mapped[str] = mapped_column(String, nullable=False)
    chart_context: Mapped[str] = mapped_column(String, nullable=False)
    tool_type: Mapped[str] = mapped_column(String, nullable=False)
    # Points + style, tool-specific shape -- kept opaque so adding a 5th
    # tool later never needs a migration, same rationale as
    # verdict_cache.full_result.
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)

    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
