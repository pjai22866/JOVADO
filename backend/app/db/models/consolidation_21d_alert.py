from datetime import date, datetime

from sqlalchemy import Date, Float, Index, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Consolidation21dAlert(Base):
    """One '21-day consolidation breakout' hit per symbol per day -- a
    direct port of TAOS's my_scanners.py::scan_21d_consolidation in its
    default mode="breakout" (SCANNER_REGISTRY["21D Consolidation BO"]).
    Same own-table reasoning as the other alert tables."""

    __tablename__ = "consolidation_21d_alerts"
    __table_args__ = (
        Index("ix_india_consolidation_21d_alerts_as_of_date", "as_of_date"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)

    close: Mapped[float] = mapped_column(Float, nullable=False)
    high_21d: Mapped[float] = mapped_column(Float, nullable=False)
    vol_x_avg: Mapped[float] = mapped_column(Float, nullable=False)
    range_pct: Mapped[float] = mapped_column(Float, nullable=False)
