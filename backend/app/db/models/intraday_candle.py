from datetime import datetime

from sqlalchemy import Numeric, String
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IntradayCandle(Base):
    """Raw, immutable 1-minute/60-minute OHLCV candles from Upstox V3's
    historical-candle endpoint (app/engines/data/upstox/candles.py).

    This is the source data the footprint engine (buy/sell classification
    per intrabar, aggregated by price level) will read from -- never
    overwritten by derived calculations, per the master prompt's raw-data-
    stays-raw rule. `source` exists so a future second data vendor doesn't
    require a schema change."""

    __tablename__ = "intraday_candles"
    __table_args__ = {"schema": "india"}

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    timeframe: Mapped[str] = mapped_column(String, primary_key=True)  # '1minute' | '60minute'
    ts: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), primary_key=True)  # candle open time, IST

    open: Mapped[float | None] = mapped_column(Numeric)
    high: Mapped[float | None] = mapped_column(Numeric)
    low: Mapped[float | None] = mapped_column(Numeric)
    close: Mapped[float | None] = mapped_column(Numeric)
    volume: Mapped[float | None] = mapped_column(Numeric)

    source: Mapped[str] = mapped_column(String, nullable=False, server_default="upstox_v3")
    fetched_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
