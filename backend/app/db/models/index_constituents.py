from sqlalchemy import Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IndexMeta(Base):
    """Per-index metadata (ticker for live value/chg%, category). One row
    per index regardless of whether it has a constituent list — some
    indices (e.g. Nifty Midsmallcap 400) are value-only, no constituents,
    but still need a ticker for the All Index live-value endpoint."""

    __tablename__ = "indices"
    __table_args__ = {"schema": "india"}

    index_name: Mapped[str] = mapped_column(String, primary_key=True)
    category: Mapped[str | None] = mapped_column(String)
    ticker: Mapped[str | None] = mapped_column(String)
    # Upstox NSE_INDEX instrument key (e.g. "NSE_INDEX|Nifty Metal") for
    # get_live_index_values()'s primary data path -- see
    # scripts/seed_upstox_index_keys.py. NULL for the synthetic F&O
    # Stocks pseudo-index and for any index not yet manually mapped.
    upstox_instrument_key: Mapped[str | None] = mapped_column(String)


class IndexConstituent(Base):
    """Index -> constituent stock membership. Promoted from the Streamlit
    project's static `nifty_indices.py` dict into a seed table so the All
    Index endpoints can query it like any other data. Not every index has
    rows here — value-only indices (see IndexMeta) have none."""

    __tablename__ = "index_constituents"
    __table_args__ = (
        Index("ix_india_index_constituents_symbol", "symbol"),
        {"schema": "india"},
    )

    index_name: Mapped[str] = mapped_column(String, primary_key=True)
    symbol: Mapped[str] = mapped_column(String, primary_key=True)
