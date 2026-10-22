"""Quote and recoverable audit storage, separate from official daily closes."""
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, Float, Identity, String
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IndexQuoteLatest(Base):
    __tablename__ = "index_quote_latest"
    __table_args__ = {"schema": "india"}
    index_name: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)


class IndexHistoryQuarantine(Base):
    __tablename__ = "index_history_quarantine"
    __table_args__ = {"schema": "india"}
    index_name: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(String, nullable=False)
    quarantined_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)


class IndexMembershipArchive(Base):
    __tablename__ = "index_membership_archive"
    __table_args__ = {"schema": "india"}
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    index_name: Mapped[str] = mapped_column(String, nullable=False)
    symbols: Mapped[list] = mapped_column(JSONB, nullable=False)
    source_url: Mapped[str] = mapped_column(String, nullable=False)
    archived_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)


class IndexDataRecoveryAudit(Base):
    __tablename__ = "index_data_recovery_audit"
    __table_args__ = {"schema": "india"}
    scope: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)


class RejectedMarketDate(Base):
    __tablename__ = "rejected_market_dates"
    __table_args__ = {"schema": "india"}
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    source_ref: Mapped[str] = mapped_column(String, nullable=False)


class PriceCalendarQuarantine(Base):
    __tablename__ = "price_calendar_quarantine"
    __table_args__ = {"schema": "india"}
    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    reason: Mapped[str] = mapped_column(String, nullable=False)
    quarantined_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
