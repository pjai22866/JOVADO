from datetime import date

from sqlalchemy import Date, Float, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IndexValueHistory(Base):
    """Short per-index trailing time series of successfully-fetched
    yfinance close values -- written by get_live_index_values()
    (app/engines/research/all_index.py) every time a fetch returns any
    usable row(s), read back when a later fetch returns nothing (0 rows
    / a real 404) so the tile can fall back to the last known value
    instead of showing "-". Deliberately a small time series, not a
    single-slot "last value" cache: storing whatever trailing days a
    fetch happens to return lets an index compute today's chg% against
    our own history the moment it degrades to a 1-row response, without
    waiting a full day-over-day cycle to bootstrap. index_name is not a
    strict FK to india.indices (same convention as index_constituents)."""

    __tablename__ = "index_value_history"
    __table_args__ = {"schema": "india"}

    index_name: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[float] = mapped_column(Float, nullable=False)
