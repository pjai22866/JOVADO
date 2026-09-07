from datetime import date, datetime

from sqlalchemy import Date, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UpstoxBackfillJob(Base):
    """Resumability checkpoint for app/engines/data/jobs/upstox_backfill.py.
    One row per (symbol, timeframe): tracks the oldest to_date the job has
    already fetched down to, so a killed/restarted run skips completed
    chunks instead of re-fetching them. `status` is 'in_progress' | 'done'
    | 'error' -- 'error' rows are retried on the next run rather than
    silently skipped."""

    __tablename__ = "upstox_backfill_jobs"
    __table_args__ = {"schema": "india"}

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    timeframe: Mapped[str] = mapped_column(String, primary_key=True)

    last_completed_to_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String, nullable=False, server_default="in_progress")
    error: Mapped[str | None] = mapped_column(String)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
