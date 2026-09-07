from datetime import date

from sqlalchemy import Date, Float, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SymbolHeat(Base):
    """Latest-state-per-symbol OBV/RSI-derived heat classification --
    written by the daily batch (app/engines/data/jobs/
    compute_symbol_heat.py), read by the Indices tile grid to build
    each tile's breadth bar + heat-dot strip
    (get_live_index_values() joins this against india.index_constituents
    for the index's members). Unlike india.index_value_history, this is
    NOT a time series -- only the latest state per symbol matters for
    rendering today's tiles, so `date` is a plain column (last-computed
    marker), not part of the primary key."""

    __tablename__ = "symbol_heat"
    __table_args__ = {"schema": "india"}

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    chg_pct: Mapped[float | None] = mapped_column(Float)
    heat: Mapped[str] = mapped_column(String, nullable=False)
