from datetime import date

from sqlalchemy import Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IndexParticipationSnapshot(Base):
    """One derived, date-bound breadth record for one real market index.

    This is not a second copy of stock delivery or seasonality.  It preserves
    the aggregate evidence calculated from the canonical stock ``prices`` and
    ``monthly_returns`` sources, with coverage fields so a partial universe is
    never presented as a complete index read.
    """

    __tablename__ = "index_participation_snapshots"
    __table_args__ = {"schema": "india"}

    index_name: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    source_price_date: Mapped[date | None] = mapped_column(Date)
    constituent_count: Mapped[int] = mapped_column(Integer, nullable=False)
    price_coverage_count: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_coverage_count: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_rising_count: Mapped[int] = mapped_column(Integer, nullable=False)
    obv_coverage_count: Mapped[int] = mapped_column(Integer, nullable=False)
    obv_rising_count: Mapped[int] = mapped_column(Integer, nullable=False)
    volume_coverage_count: Mapped[int] = mapped_column(Integer, nullable=False)
    volume_expansion_count: Mapped[int] = mapped_column(Integer, nullable=False)
    seasonality_coverage_count: Mapped[int] = mapped_column(Integer, nullable=False)
    seasonality_positive_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str | None] = mapped_column(String)
