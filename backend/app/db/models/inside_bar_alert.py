from datetime import date, datetime

from sqlalchemy import BigInteger, Date, Float, Index, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class InsideBarAlert(Base):
    """One 'today's range sits inside yesterday's range' hit per symbol per
    day — a direct port of TAOS's my_scanners.py::scan_inside_bar (the
    SCANNER_REGISTRY["Inside Bar"] entry), written by the daily detection
    batch (app/engines/data/jobs/detect_inside_bar.py). Deliberately its
    own table rather than an extension of india.pattern_alerts or
    india.staircase_alerts — same reasoning as StaircaseAlert's own
    docstring: this is a plain current-state observation (no historical-
    match concept, no JSONB payload), so the denormalized columns already
    are the whole shape."""

    __tablename__ = "inside_bar_alerts"
    __table_args__ = (
        Index("ix_india_inside_bar_alerts_as_of_date", "as_of_date"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)

    close: Mapped[float] = mapped_column(Float, nullable=False)
    today_range: Mapped[float] = mapped_column(Float, nullable=False)
    prev_range: Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[int] = mapped_column(BigInteger, nullable=False)
