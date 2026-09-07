from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, Identity, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FoOi(Base):
    """Daily F&O open interest bhavcopy. Only touched by Research for Stock
    Profile's optional F&O panel (ATM IV, OI buildup) — the full F&O module
    is a later build phase.

    `strike` is NULL for futures rows (instrument STF/IDF), so it can't be
    part of a Postgres primary key the way it was in SQLite (which doesn't
    enforce NOT NULL on composite PK columns). Uses a surrogate `id` PK plus
    a NULLS NOT DISTINCT unique constraint on the natural key, so NULL
    strikes still dedupe correctly and `strike IS NULL` keeps meaning
    'no strike / futures row'."""

    __tablename__ = "fo_oi"
    __table_args__ = (
        UniqueConstraint(
            "date", "symbol", "instrument", "expiry", "strike", "option_type",
            name="uq_india_fo_oi_natural_key",
            postgresql_nulls_not_distinct=True,
        ),
        {"schema": "india"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    instrument: Mapped[str] = mapped_column(String, nullable=False)
    expiry: Mapped[date] = mapped_column(Date, nullable=False)
    strike: Mapped[float | None] = mapped_column(Numeric)
    option_type: Mapped[str] = mapped_column(String, nullable=False)
    oi: Mapped[int | None] = mapped_column(BigInteger)
    chg_oi: Mapped[int | None] = mapped_column(BigInteger)
    volume: Mapped[int | None] = mapped_column(BigInteger)
    close: Mapped[float | None] = mapped_column(Numeric)


class FoCandle(Base):
    """F&O-scanner-originated intraday/day OHLCV+OI candles. Covers only
    the ~215 F&O-eligible symbols the old scanner tracked — NOT the full
    equity universe in `prices`. Stock Profile's 15m/1H chart timeframes
    and F&O OI mini-card both read this and must degrade per-symbol
    (disabled/"not available") rather than assume coverage."""

    __tablename__ = "fo_candles"
    __table_args__ = {"schema": "india"}

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    timeframe: Mapped[str] = mapped_column(String, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    open: Mapped[float | None] = mapped_column(Numeric)
    high: Mapped[float | None] = mapped_column(Numeric)
    low: Mapped[float | None] = mapped_column(Numeric)
    close: Mapped[float | None] = mapped_column(Numeric)
    volume: Mapped[float | None] = mapped_column(Numeric)
    oi: Mapped[float | None] = mapped_column(Numeric)


class FiiDii(Base):
    __tablename__ = "fii_dii"
    __table_args__ = {"schema": "india"}

    date: Mapped[date] = mapped_column(Date, primary_key=True)
    fii_buy: Mapped[float | None] = mapped_column(Numeric)
    fii_sell: Mapped[float | None] = mapped_column(Numeric)
    fii_net: Mapped[float | None] = mapped_column(Numeric)
    dii_buy: Mapped[float | None] = mapped_column(Numeric)
    dii_sell: Mapped[float | None] = mapped_column(Numeric)
    dii_net: Mapped[float | None] = mapped_column(Numeric)
