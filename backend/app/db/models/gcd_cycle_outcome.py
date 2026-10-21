"""Persisted, factual follow-through for a live GCD calendar window.

This table stores only derived audit facts for windows that JOVADO was already
tracking.  It never duplicates raw OHLCV data: price history remains solely in
``india.prices`` and is re-read whenever the tracker updates a result.
"""
from datetime import date, datetime

from sqlalchemy import Date, Float, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class GcdCycleOutcome(Base):
    """One scheduled/current/completed factual outcome per cycle window."""

    __tablename__ = "gcd_cycle_outcomes"
    __table_args__ = (
        Index("ix_india_gcd_cycle_outcomes_status_anchor", "status", "calendar_anchor"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    cycle_id: Mapped[str] = mapped_column(String, primary_key=True)
    window_year: Mapped[int] = mapped_column(Integer, primary_key=True)
    calendar_anchor: Mapped[date] = mapped_column(Date, nullable=False)
    direction: Mapped[str] = mapped_column(String, nullable=False)
    window_sessions: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    source_as_of: Mapped[date] = mapped_column(Date, nullable=False)
    entry_date: Mapped[date | None] = mapped_column(Date)
    exit_date: Mapped[date | None] = mapped_column(Date)
    entry_close: Mapped[float | None] = mapped_column(Float)
    exit_close: Mapped[float | None] = mapped_column(Float)
    raw_return_pct: Mapped[float | None] = mapped_column(Float)
    directed_return_pct: Mapped[float | None] = mapped_column(Float)
    maximum_adverse_pct: Mapped[float | None] = mapped_column(Float)
    outcome: Mapped[str | None] = mapped_column(String)
    historical_evidence: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
