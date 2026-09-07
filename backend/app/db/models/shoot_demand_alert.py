from datetime import date, datetime

from sqlalchemy import Date, Float, Index, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ShootDemandAlert(Base):
    """One 'Shoot From Demand Zone' hit per symbol per day -- a direct
    port of TAOS's my_scanners.py::scan_shoot_demand (the
    SCANNER_REGISTRY["Shoot From Demand Zone"] entry). Same own-table
    reasoning as the other alert tables."""

    __tablename__ = "shoot_demand_alerts"
    __table_args__ = (
        Index("ix_india_shoot_demand_alerts_as_of_date", "as_of_date"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)

    close: Mapped[float] = mapped_column(Float, nullable=False)
    today_gain_pct: Mapped[float] = mapped_column(Float, nullable=False)
    prev_chg_pct: Mapped[float] = mapped_column(Float, nullable=False)
    prev2_chg_pct: Mapped[float] = mapped_column(Float, nullable=False)
