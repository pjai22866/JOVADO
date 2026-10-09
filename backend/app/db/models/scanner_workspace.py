"""Persistence for scanner source snapshots, strategy memberships and user lists.

Raw scanner membership, automatic strategy decisions and user-created filters
are intentionally separate tables. This lets the application show exactly
where a symbol came from without a personal filter ever changing source data.
"""
from datetime import date, datetime

from sqlalchemy import Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ScannerRun(Base):
    __tablename__ = "scanner_runs"
    __table_args__ = (UniqueConstraint("scanner_id", "as_of_date", "run_kind", name="uq_scanner_run_date_kind"), {"schema": "india"})

    run_id: Mapped[str] = mapped_column(String, primary_key=True)
    scanner_id: Mapped[str] = mapped_column(String, nullable=False)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    run_kind: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, server_default="IMPORTED")
    source_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    checksum: Mapped[str | None] = mapped_column(String)
    source_url: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    imported_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class ScannerMembership(Base):
    __tablename__ = "scanner_memberships"
    __table_args__ = (
        UniqueConstraint("run_id", "symbol", name="uq_scanner_membership_run_symbol"),
        Index("ix_scanner_memberships_symbol_date", "symbol", "as_of_date"),
        Index("ix_scanner_memberships_scanner_date", "scanner_id", "as_of_date"),
        {"schema": "india"},
    )

    membership_id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("india.scanner_runs.run_id", ondelete="CASCADE"), nullable=False)
    scanner_id: Mapped[str] = mapped_column(String, nullable=False)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    result_status: Mapped[str] = mapped_column(String, nullable=False, server_default="MATCH")
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class StrategyMembership(Base):
    __tablename__ = "strategy_memberships"
    __table_args__ = (
        UniqueConstraint("symbol", "strategy_key", name="uq_strategy_membership_symbol_key"),
        Index("ix_strategy_memberships_strategy_status", "strategy_key", "status"),
        {"schema": "india"},
    )

    membership_id: Mapped[str] = mapped_column(String, primary_key=True)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    strategy_key: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    invalidation_timeframe: Mapped[str] = mapped_column(String, nullable=False)
    invalidation_level: Mapped[float | None] = mapped_column(nullable=True)
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    entered_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class StrategyMembershipEvent(Base):
    __tablename__ = "strategy_membership_events"
    __table_args__ = (Index("ix_strategy_membership_events_symbol_time", "symbol", "occurred_at"), {"schema": "india"})

    event_id: Mapped[str] = mapped_column(String, primary_key=True)
    membership_id: Mapped[str] = mapped_column(ForeignKey("india.strategy_memberships.membership_id", ondelete="CASCADE"), nullable=False)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    strategy_key: Mapped[str] = mapped_column(String, nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String)
    current_status: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    occurred_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class PersonalFilter(Base):
    __tablename__ = "personal_filters"
    __table_args__ = ({"schema": "india"},)

    filter_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    universe: Mapped[str] = mapped_column(String, nullable=False, server_default="scanner_universe")
    conditions: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class ManualWatchlistItem(Base):
    __tablename__ = "manual_watchlist_items"
    __table_args__ = ({"schema": "india"},)

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class ManualWatchlistFlag(Base):
    __tablename__ = "manual_watchlist_flags"
    __table_args__ = (UniqueConstraint("symbol", "flag_key", name="uq_manual_watchlist_flag_symbol_key"), {"schema": "india"})

    flag_id: Mapped[str] = mapped_column(String, primary_key=True)
    symbol: Mapped[str] = mapped_column(ForeignKey("india.manual_watchlist_items.symbol", ondelete="CASCADE"), nullable=False)
    flag_key: Mapped[str] = mapped_column(String, nullable=False)
    label: Mapped[str] = mapped_column(String, nullable=False)
    color: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class WatchlistList(Base):
    """A user-visible grouping for the existing personal watchlist.

    The legacy manual_watchlist_items table remains the canonical record for
    symbols, notes and flags.  Lists are deliberately a separate mapping so a
    symbol can be in more than one list without duplicating or losing it.
    """

    __tablename__ = "watchlist_lists"
    __table_args__ = (UniqueConstraint("name", name="uq_watchlist_list_name"), {"schema": "india"})

    list_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class WatchlistListMember(Base):
    __tablename__ = "watchlist_list_members"
    __table_args__ = (UniqueConstraint("list_id", "symbol", name="uq_watchlist_list_member"), {"schema": "india"})

    membership_id: Mapped[str] = mapped_column(String, primary_key=True)
    list_id: Mapped[str] = mapped_column(ForeignKey("india.watchlist_lists.list_id", ondelete="CASCADE"), nullable=False)
    symbol: Mapped[str] = mapped_column(ForeignKey("india.manual_watchlist_items.symbol", ondelete="CASCADE"), nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False, server_default="manual")
    added_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class RiskPlan(Base):
    __tablename__ = "risk_plans"
    __table_args__ = ({"schema": "india"},)

    plan_id: Mapped[str] = mapped_column(String, primary_key=True)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    direction: Mapped[str] = mapped_column(String, nullable=False)
    capital_available: Mapped[float] = mapped_column(nullable=False)
    max_loss: Mapped[float] = mapped_column(nullable=False)
    entry_price: Mapped[float] = mapped_column(nullable=False)
    stop_loss: Mapped[float] = mapped_column(nullable=False)
    target_price: Mapped[float | None] = mapped_column(nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    sizing_mode: Mapped[str] = mapped_column(String, nullable=False, server_default="MAX_LOSS")
    instrument_type: Mapped[str] = mapped_column(String, nullable=False, server_default="EQUITY")
    expiry_date: Mapped[date | None] = mapped_column(Date)
    strike_price: Mapped[float | None] = mapped_column(nullable=True)
    option_side: Mapped[str | None] = mapped_column(String)
    lot_size: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    setup: Mapped[str | None] = mapped_column(String)
    thesis: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    # Plans are intentionally allowed to remain outside a portfolio. A plan is
    # research until the user explicitly records a real position.
    portfolio_id: Mapped[str | None] = mapped_column(ForeignKey("india.portfolios.portfolio_id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class PositionRecord(Base):
    __tablename__ = "position_records"
    __table_args__ = ({"schema": "india"},)

    position_id: Mapped[str] = mapped_column(String, primary_key=True)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    direction: Mapped[str] = mapped_column(String, nullable=False)
    opened_on: Mapped[date] = mapped_column(Date, nullable=False)
    entry_price: Mapped[float] = mapped_column(nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    stop_loss: Mapped[float] = mapped_column(nullable=False)
    target_price: Mapped[float | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, server_default="OPEN")
    instrument_type: Mapped[str] = mapped_column(String, nullable=False, server_default="EQUITY")
    expiry_date: Mapped[date | None] = mapped_column(Date)
    strike_price: Mapped[float | None] = mapped_column(nullable=True)
    option_side: Mapped[str | None] = mapped_column(String)
    lot_size: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    setup: Mapped[str | None] = mapped_column(String)
    thesis: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    portfolio_id: Mapped[str | None] = mapped_column(ForeignKey("india.portfolios.portfolio_id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class PositionExit(Base):
    """A realised full or partial exit against one manually recorded position."""

    __tablename__ = "position_exits"
    __table_args__ = (Index("ix_position_exits_position", "position_id", "exited_on"), {"schema": "india"})

    exit_id: Mapped[str] = mapped_column(String, primary_key=True)
    position_id: Mapped[str] = mapped_column(ForeignKey("india.position_records.position_id", ondelete="CASCADE"), nullable=False)
    exited_on: Mapped[date] = mapped_column(Date, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    exit_price: Mapped[float] = mapped_column(nullable=False)
    # Store the basis at the time of the exit. Later averaging-in must never
    # rewrite the realised history of an earlier parcel.
    cost_basis: Mapped[float | None] = mapped_column(nullable=True)
    charges: Mapped[float] = mapped_column(nullable=False, server_default="0")
    exit_reason: Mapped[str | None] = mapped_column(String)
    is_final_exit: Mapped[bool] = mapped_column(nullable=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class PositionAddition(Base):
    """An extra purchase added to an already-open Portfolio position."""

    __tablename__ = "position_additions"
    __table_args__ = (Index("ix_position_additions_position", "position_id", "added_on"), {"schema": "india"})

    addition_id: Mapped[str] = mapped_column(String, primary_key=True)
    position_id: Mapped[str] = mapped_column(ForeignKey("india.position_records.position_id", ondelete="CASCADE"), nullable=False)
    added_on: Mapped[date] = mapped_column(Date, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_price: Mapped[float] = mapped_column(nullable=False)
    charges: Mapped[float] = mapped_column(nullable=False, server_default="0")
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class TradeGateReview(Base):
    """Saved hybrid automatic/manual pre-trade checklist for one symbol."""

    __tablename__ = "trade_gate_reviews"
    __table_args__ = (Index("ix_trade_gate_reviews_portfolio_symbol", "portfolio_id", "symbol"), {"schema": "india"})

    review_id: Mapped[str] = mapped_column(String, primary_key=True)
    portfolio_id: Mapped[str] = mapped_column(ForeignKey("india.portfolios.portfolio_id", ondelete="CASCADE"), nullable=False)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    setup: Mapped[str | None] = mapped_column(String)
    decision: Mapped[str] = mapped_column(String, nullable=False, server_default="WATCH")
    checklist_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    notes: Mapped[str | None] = mapped_column(Text)
    reviewed_on: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class DailyJournalEntry(Base):
    """Short daily discipline note scoped to a protected Portfolio."""

    __tablename__ = "daily_journal_entries"
    __table_args__ = (Index("ix_daily_journal_entries_portfolio_date", "portfolio_id", "entry_date"), {"schema": "india"})

    journal_id: Mapped[str] = mapped_column(String, primary_key=True)
    portfolio_id: Mapped[str] = mapped_column(ForeignKey("india.portfolios.portfolio_id", ondelete="CASCADE"), nullable=False)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class Portfolio(Base):
    """A separately protected personal capital account.

    Passwords are never stored directly. The server keeps only a salted
    derived hash and short-lived session token hashes.
    """

    __tablename__ = "portfolios"
    __table_args__ = (UniqueConstraint("name", name="uq_portfolio_name"), {"schema": "india"})

    portfolio_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    initial_capital: Mapped[float] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class PortfolioSession(Base):
    __tablename__ = "portfolio_sessions"
    __table_args__ = (Index("ix_portfolio_sessions_token", "token_hash"), {"schema": "india"})

    session_id: Mapped[str] = mapped_column(String, primary_key=True)
    portfolio_id: Mapped[str] = mapped_column(ForeignKey("india.portfolios.portfolio_id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class TradingTrackerImport(Base):
    """Read-only snapshot of a user-imported personal tracker workbook.

    The workbook remains the user's source file.  JOVADO stores only the
    parsed tracker fields required to present it alongside the private
    watchlist and research chart.
    """

    __tablename__ = "trading_tracker_imports"
    __table_args__ = ({"schema": "india"},)

    import_id: Mapped[str] = mapped_column(String, primary_key=True)
    source_filename: Mapped[str] = mapped_column(String, nullable=False)
    snapshot_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    imported_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
