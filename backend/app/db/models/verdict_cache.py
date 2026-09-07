from datetime import date, datetime

from sqlalchemy import Date, Index, SmallInteger, String, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class VerdictCache(Base):
    """One cached Smart Engine verdict per symbol per day. Recomputed
    in-process at the end of the daily fetch job; read path falls back to a
    synchronous on-demand compute on a cache miss and writes the result back
    here. `full_result` holds the entire `full_analysis()` dict so this
    table never needs a migration when Smart Engine's internal scoring
    output shape changes; the other columns are denormalized for fast
    filtering/sorting."""

    __tablename__ = "verdict_cache"
    __table_args__ = (
        Index("ix_india_verdict_cache_computed_at", "computed_at"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)
    signal: Mapped[str | None] = mapped_column(String)
    signal_type: Mapped[str | None] = mapped_column(String)
    score: Mapped[int | None] = mapped_column(SmallInteger)
    max_score: Mapped[int | None] = mapped_column(SmallInteger)
    confidence: Mapped[int | None] = mapped_column(SmallInteger)
    confidence_band: Mapped[str | None] = mapped_column(String)
    full_result: Mapped[dict] = mapped_column(JSONB, nullable=False)
