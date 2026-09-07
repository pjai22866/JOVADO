from datetime import date, datetime

from sqlalchemy import Date, Float, Index, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SrSwaveAlert(Base):
    """One 'SR Trading (S Wave)' multi-timeframe RSI confluence hit per
    symbol per day -- a direct port of TAOS's my_scanners.py::
    scan_sr_swave (SCANNER_REGISTRY["SR Trading (S Wave)"]). Same
    own-table reasoning as the other alert tables."""

    __tablename__ = "sr_swave_alerts"
    __table_args__ = (
        Index("ix_india_sr_swave_alerts_as_of_date", "as_of_date"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)

    close: Mapped[float] = mapped_column(Float, nullable=False)
    rsi9_daily: Mapped[float] = mapped_column(Float, nullable=False)
    rsi9_weekly: Mapped[float] = mapped_column(Float, nullable=False)
    rsi9_monthly: Mapped[float] = mapped_column(Float, nullable=False)
