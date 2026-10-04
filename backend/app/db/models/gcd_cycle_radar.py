"""Persisted, after-market GCD Cycle Radar research queue."""
from datetime import date, datetime

from sqlalchemy import Date, Float, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class GcdCycleRadarRun(Base):
    """One completed daily radar batch, including coverage honesty counts."""

    __tablename__ = "gcd_cycle_radar_runs"
    __table_args__ = {"schema": "india"}

    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    universe_count: Mapped[int] = mapped_column(Integer, nullable=False)
    analysed_count: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False)
    ready_count: Mapped[int] = mapped_column(Integer, nullable=False)
    watching_count: Mapped[int] = mapped_column(Integer, nullable=False)
    cycle_only_count: Mapped[int] = mapped_column(Integer, nullable=False)
    insufficient_history_count: Mapped[int] = mapped_column(Integer, nullable=False)
    stale_data_count: Mapped[int] = mapped_column(Integer, nullable=False)
    no_window_count: Mapped[int] = mapped_column(Integer, nullable=False)
    processing_error_count: Mapped[int] = mapped_column(Integer, nullable=False)
    issue: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )


class GcdCycleRadarCandidate(Base):
    """A bounded annual GCD calendar, stored once per stock and completed batch."""

    __tablename__ = "gcd_cycle_radar_candidates"
    __table_args__ = (
        Index("ix_india_gcd_cycle_radar_candidates_as_of_stage", "as_of_date", "stage"),
        {"schema": "india"},
    )

    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    stage: Mapped[str] = mapped_column(String, nullable=False)
    days_to_window: Mapped[int] = mapped_column(Integer, nullable=False)
    priority: Mapped[float] = mapped_column(Float, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
