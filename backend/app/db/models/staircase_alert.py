from datetime import date, datetime

from sqlalchemy import Boolean, Date, Index, SmallInteger, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class StaircaseAlert(Base):
    """One 'notable accumulation signal' per symbol per day — a sustained
    delivery staircase and/or a unanimous bullish 3-way vote (delivery /
    OBV / Breakout-Retracement), written by the daily detection batch
    (app/engines/data/jobs/detect_staircase_alerts.py). Deliberately a
    separate table from india.pattern_alerts rather than an extension of
    it — this alert type has no historical-match concept at all (no
    match_date/distance/outcome), it's a current-state observation, not
    "here's what a similar past situation did." full_result JSONB isn't
    needed either: unlike pattern_alerts there's no nested target/match/
    outcome payload to preserve, the denormalized columns already are
    the whole shape."""

    __tablename__ = "staircase_alerts"
    __table_args__ = (
        Index("ix_india_staircase_alerts_as_of_date", "as_of_date"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)

    trigger_type: Mapped[str] = mapped_column(String, nullable=False)  # "staircase" | "vote" | "both"
    staircase_active: Mapped[bool] = mapped_column(Boolean, nullable=False)
    staircase_days: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    vote_headline: Mapped[str] = mapped_column(String, nullable=False)
    vote_sentence: Mapped[str] = mapped_column(String, nullable=False)
    obv_divergence: Mapped[str] = mapped_column(String, nullable=False)
    breakout_verdict: Mapped[str | None] = mapped_column(String)
