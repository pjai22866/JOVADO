from datetime import date, datetime

from sqlalchemy import BigInteger, Date, Float, Index, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Ema20Alert(Base):
    """One '20 EMA pullback' hit per symbol per day -- a direct port of
    TAOS's my_scanners.py::scan_20ema (the SCANNER_REGISTRY["20 EMA"]
    entry). Same own-table reasoning as InsideBarAlert/DailyBreakoutAlert:
    plain current-state observation, denormalized columns are the whole
    shape."""

    __tablename__ = "ema20_alerts"
    __table_args__ = (
        Index("ix_india_ema20_alerts_as_of_date", "as_of_date"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)

    close: Mapped[float] = mapped_column(Float, nullable=False)
    ema20: Mapped[float] = mapped_column(Float, nullable=False)
    chg_pct: Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[int] = mapped_column(BigInteger, nullable=False)
