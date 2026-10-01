"""Audit trail for JOVADO's after-market data refresh.

The refresh itself is deliberately separate from report generation.  This
table answers a basic but important question for every report and screen:
which market-data refresh completed successfully, and was its source fresh?
"""
from datetime import date, datetime

from sqlalchemy import Date, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MarketRefreshRun(Base):
    __tablename__ = "market_refresh_runs"
    __table_args__ = (
        Index("ix_market_refresh_runs_pipeline_started", "pipeline_key", "started_at"),
        {"schema": "india"},
    )

    run_id: Mapped[str] = mapped_column(String, primary_key=True)
    pipeline_key: Mapped[str] = mapped_column(String, nullable=False)
    market_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    error: Mapped[str | None] = mapped_column(Text)
