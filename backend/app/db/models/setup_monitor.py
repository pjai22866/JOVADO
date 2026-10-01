from datetime import datetime

from sqlalchemy import Index, String, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SetupMonitorState(Base):
    __tablename__ = "setup_monitor_states"
    __table_args__ = ({"schema": "india"},)

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    report_id: Mapped[str] = mapped_column(String, nullable=False)
    snapshot_id: Mapped[str] = mapped_column(String, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String, nullable=False)
    overall_state: Mapped[str] = mapped_column(String, nullable=False)
    observation: Mapped[dict] = mapped_column(JSONB, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class SetupMonitorEvent(Base):
    __tablename__ = "setup_monitor_events"
    __table_args__ = (
        Index("ix_setup_monitor_events_symbol_time", "symbol", "observed_at"),
        {"schema": "india"},
    )

    transition_id: Mapped[str] = mapped_column(String, primary_key=True)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    report_id: Mapped[str] = mapped_column(String, nullable=False)
    previous_report_id: Mapped[str | None] = mapped_column(String)
    previous_state: Mapped[str | None] = mapped_column(String)
    current_state: Mapped[str] = mapped_column(String, nullable=False)
    transition_kind: Mapped[str] = mapped_column(String, nullable=False)
    alert_eligible: Mapped[bool] = mapped_column(nullable=False, default=False)
    observed_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
