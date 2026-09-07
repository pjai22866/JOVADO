from datetime import date, datetime

from sqlalchemy import Date, Float, Index, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CupPatternAlert(Base):
    """One 'within 2% of 52-week high, on above-average volume' hit per
    symbol per day -- a direct port of TAOS's my_scanners.py::
    scan_cup_pattern (SCANNER_REGISTRY["Cup Pattern (52w High)"]). Same
    own-table reasoning as the other alert tables."""

    __tablename__ = "cup_pattern_alerts"
    __table_args__ = (
        Index("ix_india_cup_pattern_alerts_as_of_date", "as_of_date"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)

    close: Mapped[float] = mapped_column(Float, nullable=False)
    high_52w: Mapped[float] = mapped_column(Float, nullable=False)
    below_high_pct: Mapped[float] = mapped_column(Float, nullable=False)
    vol_x_avg: Mapped[float] = mapped_column(Float, nullable=False)
