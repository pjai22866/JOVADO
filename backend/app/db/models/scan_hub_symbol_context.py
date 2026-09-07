from datetime import date

from sqlalchemy import Date, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ScanHubSymbolContext(Base):
    """Latest-state-per-symbol OBV/delivery/seasonality context for the
    Scan Hub "All Matches" view -- written by the daily batch
    (app/engines/data/jobs/compute_scan_hub_context.py), read by the
    All Matches aggregation to populate its OBV/Deliv/Season columns.

    Reuses compute_symbol_snapshot() (app/engines/research/all_index.py),
    the same non-composite OBV-trend/delivery-state logic already used by
    Indices' constituent tables and symbol_heat -- extended here to the
    full scanner-matched symbol set (today ~1,900 symbols, only 34% of
    which are index constituents and so already covered by symbol_heat's
    764-symbol scope) rather than a second implementation.

    Unlike the 21 scanner alert tables, this is NOT a time series --
    same reasoning as symbol_heat.py: only the latest state per symbol
    matters for rendering today's All Matches table, so `date` is a
    plain last-computed marker, not part of the primary key."""

    __tablename__ = "scan_hub_symbol_context"
    __table_args__ = {"schema": "india"}

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)

    # Price/chg_pct/rsi (2026-09-03): compute_symbol_snapshot() already
    # returns these -- ltp/chg_pct/rsi were computed but discarded by the
    # original build. EOD close (from the same india.prices row already
    # loaded for OBV/Deliv), not a live intraday quote -- confirmed with
    # Jaimin: keeps this column consistent with every other once-daily
    # precomputed number on the All Matches page rather than being the
    # one live-fetched field on an otherwise-batch page.
    ltp: Mapped[float | None] = mapped_column(Float)
    chg_pct: Mapped[float | None] = mapped_column(Float)
    rsi: Mapped[float | None] = mapped_column(Float)
    # Bulk-loaded from india.sectors (same table/pattern get_index_constituents()
    # already uses) -- covers ~84% of a typical day's matched-symbol set,
    # same "not a new case to invent" gap all_index.py already documents
    # for this table; null for the rest.
    sector: Mapped[str | None] = mapped_column(String)

    obv_trend: Mapped[str] = mapped_column(String, nullable=False)
    divergence: Mapped[str] = mapped_column(String, nullable=False)
    deliv_pct: Mapped[float | None] = mapped_column(Float)
    deliv_avg_20d: Mapped[float | None] = mapped_column(Float)
    deliv_state: Mapped[str] = mapped_column(String, nullable=False)
    seasonality_return: Mapped[float | None] = mapped_column(Float)
    seasonality_win_rate: Mapped[float | None] = mapped_column(Float)
    seasonality_years: Mapped[int] = mapped_column(Integer, nullable=False)
