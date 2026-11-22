from datetime import date

from sqlalchemy import BigInteger, Date, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Price(Base):
    """Daily NSE bhavcopy: OHLCV + delivery %. Source of truth for the
    Research module (Stock Profile, All Index, Sector Heatmap, Seasonality
    inputs)."""

    __tablename__ = "prices"
    __table_args__ = (
        Index("ix_india_prices_date", "date"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    open: Mapped[float | None] = mapped_column(Numeric)
    high: Mapped[float | None] = mapped_column(Numeric)
    low: Mapped[float | None] = mapped_column(Numeric)
    close: Mapped[float | None] = mapped_column(Numeric)
    volume: Mapped[int | None] = mapped_column(BigInteger)
    deliv_pct: Mapped[float | None] = mapped_column(Numeric)
    deliv_qty: Mapped[int | None] = mapped_column(BigInteger)
    series: Mapped[str | None] = mapped_column(String(8))


class BtPrice(Base):
    """5yr yfinance daily history, used only by the composite-score Backtest
    engine. Kept separate from `prices` (different source/adjustment),
    matching the existing SQLite design 1:1."""

    __tablename__ = "bt_prices"
    __table_args__ = {"schema": "india"}

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    open: Mapped[float | None] = mapped_column(Numeric)
    high: Mapped[float | None] = mapped_column(Numeric)
    low: Mapped[float | None] = mapped_column(Numeric)
    close: Mapped[float | None] = mapped_column(Numeric)
    volume: Mapped[int | None] = mapped_column(BigInteger)
