from datetime import date, datetime

from sqlalchemy import Date, Integer, Numeric, SmallInteger, String
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FootprintCandle(Base):
    """Candle-level footprint stats (app/engines/footprint/compute.py),
    master prompt sec 9. One row per symbol/timeframe/date; the per-price-
    level detail lives in FootprintLevel. Config used to produce this row
    (row_size, imbalance_threshold_pct, stacked_min_levels) is stored
    alongside the result -- every derived metric must stay reproducible
    even as defaults get tuned later (master prompt: no hidden defaults)."""

    __tablename__ = "footprint_candles"
    __table_args__ = {"schema": "india"}

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    timeframe: Mapped[str] = mapped_column(String, primary_key=True)  # 'daily' (weekly later)
    date: Mapped[date] = mapped_column(Date, primary_key=True)

    open: Mapped[float | None] = mapped_column(Numeric)
    high: Mapped[float | None] = mapped_column(Numeric)
    low: Mapped[float | None] = mapped_column(Numeric)
    close: Mapped[float | None] = mapped_column(Numeric)
    volume: Mapped[float | None] = mapped_column(Numeric)

    buy_volume: Mapped[float] = mapped_column(Numeric, nullable=False)
    sell_volume: Mapped[float] = mapped_column(Numeric, nullable=False)
    delta: Mapped[float] = mapped_column(Numeric, nullable=False)
    delta_pct: Mapped[float] = mapped_column(Numeric, nullable=False)
    max_positive_delta: Mapped[float] = mapped_column(Numeric, nullable=False)
    max_negative_delta: Mapped[float] = mapped_column(Numeric, nullable=False)

    poc: Mapped[float] = mapped_column(Numeric, nullable=False)
    vah: Mapped[float] = mapped_column(Numeric, nullable=False)
    val: Mapped[float] = mapped_column(Numeric, nullable=False)
    value_area_volume: Mapped[float] = mapped_column(Numeric, nullable=False)
    value_area_pct: Mapped[float] = mapped_column(Numeric, nullable=False)
    session_cvd: Mapped[float] = mapped_column(Numeric, nullable=False)

    row_size: Mapped[float] = mapped_column(Numeric, nullable=False)
    imbalance_threshold_pct: Mapped[float] = mapped_column(Numeric, nullable=False)
    stacked_min_levels: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    intrabar_count: Mapped[int] = mapped_column(Integer, nullable=False)
    expected_intrabar_count: Mapped[int] = mapped_column(Integer, nullable=False)
    data_quality: Mapped[str] = mapped_column(String, nullable=False)  # complete | partial | insufficient_data
    warnings: Mapped[list | None] = mapped_column(JSONB)

    engine_version: Mapped[str] = mapped_column(String, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
