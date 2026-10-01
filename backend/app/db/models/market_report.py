"""Stored daily and weekly sector-first market reports."""
from datetime import date, datetime

from sqlalchemy import Date, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MarketReport(Base):
    __tablename__ = "market_reports"
    __table_args__ = (
        UniqueConstraint("report_kind", "market_date", name="uq_market_report_kind_date"),
        {"schema": "india"},
    )

    report_id: Mapped[str] = mapped_column(String, primary_key=True)
    report_kind: Mapped[str] = mapped_column(String, nullable=False)
    market_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    source_refresh_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("india.market_refresh_runs.run_id", ondelete="SET NULL")
    )
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    issue: Mapped[str | None] = mapped_column(Text)
    generated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
