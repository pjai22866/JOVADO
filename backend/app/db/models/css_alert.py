from datetime import date, datetime

from sqlalchemy import Date, Float, Index, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CssAlert(Base):
    """One updated CSS screener hit per symbol per day."""

    __tablename__ = "css_alerts"
    __table_args__ = (
        Index("ix_india_css_alerts_as_of_date", "as_of_date"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)

    close: Mapped[float] = mapped_column(Float, nullable=False)
    rsi7_yesterday: Mapped[float] = mapped_column(Float, nullable=False)
    turnover_cr: Mapped[float] = mapped_column(Float, nullable=False)
