from datetime import date, datetime

from sqlalchemy import Date, Float, String
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IndexValueHistory(Base):
    """Completed official Nifty closes, keyed uniquely by index and session.

    Intraday and delayed fallback quotes belong in index_quote_latest.
    Legacy originals remain recoverable in index_history_quarantine.
    """

    __tablename__ = "index_value_history"
    __table_args__ = {"schema": "india"}

    index_name: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False, server_default='legacy_unverified')
    verified_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
