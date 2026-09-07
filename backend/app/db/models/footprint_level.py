from datetime import date

from sqlalchemy import Boolean, Date, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FootprintLevel(Base):
    """One price-level row within a FootprintCandle (master prompt sec 9-10)."""

    __tablename__ = "footprint_levels"
    __table_args__ = {"schema": "india"}

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    timeframe: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    price_level: Mapped[float] = mapped_column(Numeric, primary_key=True)

    buy_volume: Mapped[float] = mapped_column(Numeric, nullable=False)
    sell_volume: Mapped[float] = mapped_column(Numeric, nullable=False)
    total_volume: Mapped[float] = mapped_column(Numeric, nullable=False)
    delta: Mapped[float] = mapped_column(Numeric, nullable=False)
    buy_pct: Mapped[float] = mapped_column(Numeric, nullable=False)
    sell_pct: Mapped[float] = mapped_column(Numeric, nullable=False)

    buy_imbalance: Mapped[bool] = mapped_column(Boolean, nullable=False)
    sell_imbalance: Mapped[bool] = mapped_column(Boolean, nullable=False)
    stacked_buy: Mapped[bool] = mapped_column(Boolean, nullable=False)
    stacked_sell: Mapped[bool] = mapped_column(Boolean, nullable=False)
