from datetime import date, datetime

from sqlalchemy import Date, Float, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IpoAlert(Base):
    """One 'recently listed, fewer than 120 trading days of history' hit
    per symbol per day -- a direct port of TAOS's my_scanners.py::scan_ipo
    (SCANNER_REGISTRY["IPO / New Listings"]). Same own-table reasoning as
    the other alert tables: plain current-state observation, denormalized
    columns are the whole shape."""

    __tablename__ = "ipo_alerts"
    __table_args__ = (
        Index("ix_india_ipo_alerts_as_of_date", "as_of_date"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)

    close: Mapped[float] = mapped_column(Float, nullable=False)
    days_listed: Mapped[int] = mapped_column(Integer, nullable=False)
