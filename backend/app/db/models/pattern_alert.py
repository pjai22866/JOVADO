from datetime import date, datetime

from sqlalchemy import Boolean, Date, Float, Index, SmallInteger, String, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PatternAlert(Base):
    """One 'newly qualifying' delivery pattern per symbol per day —
    written by the daily pattern-alert detection batch (app/engines/data/
    jobs/detect_pattern_alerts.py), mirroring india.verdict_cache's own
    shape and upsert convention. tier=1 is any newly-qualifying day;
    tier=2 promotes the subset whose historical match's outcome was
    "strong" (breakout_10d and return_20d above the strong-match
    threshold). full_result holds the raw target/match/outcome payload
    for the detail view — same denormalized-columns-plus-JSONB pattern
    already used here (and for backtest_runs)."""

    __tablename__ = "pattern_alerts"
    __table_args__ = (
        Index("ix_india_pattern_alerts_as_of_date", "as_of_date"),
        Index("ix_india_pattern_alerts_tier", "tier"),
        {"schema": "india"},
    )

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    as_of_date: Mapped[date] = mapped_column(Date, primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)

    # What tripped the cross-sectional percentile cut.
    trigger_type: Mapped[str] = mapped_column(String, nullable=False)
    shock_ratio: Mapped[float | None] = mapped_column(Float)
    delivery_pct: Mapped[float | None] = mapped_column(Float)

    match_date: Mapped[date] = mapped_column(Date, nullable=False)
    distance: Mapped[float] = mapped_column(Float, nullable=False)

    # Denormalized outcome fields, for fast sort/filter without unpacking JSONB.
    return_5d: Mapped[float | None] = mapped_column(Float)
    return_10d: Mapped[float | None] = mapped_column(Float)
    return_20d: Mapped[float | None] = mapped_column(Float)
    max_drawdown_10d: Mapped[float | None] = mapped_column(Float)
    breakout_10d: Mapped[bool] = mapped_column(Boolean, nullable=False)

    # Above-SMA filters (approved 2026-08-27) -- raw values, not a
    # precomputed above_sma_50/above_sma_200 boolean: Jaimin may refine
    # what "above" means later (different period, EMA instead of SMA, a
    # % buffer), so the comparison itself lives in the read-time query,
    # not baked in here. Computed once at write time in
    # detect_pattern_alert_for_symbol() from the df already loaded for
    # the similarity search -- no extra query. Nullable because a
    # recently-listed symbol may not have 50 or 200 bars yet; that
    # filter honestly excludes it rather than guessing.
    close: Mapped[float | None] = mapped_column(Float)
    sma_50: Mapped[float | None] = mapped_column(Float)
    sma_200: Mapped[float | None] = mapped_column(Float)

    tier: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    full_result: Mapped[dict] = mapped_column(JSONB, nullable=False)
