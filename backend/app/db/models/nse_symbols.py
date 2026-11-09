from datetime import date, datetime

from sqlalchemy import Date, String
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class NseSymbol(Base):
    __tablename__ = "nse_symbols"
    __table_args__ = {"schema": "india"}

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str | None] = mapped_column(String)
    series: Mapped[str | None] = mapped_column(String)
    listed: Mapped[date | None] = mapped_column(Date)
    retired_on: Mapped[date | None] = mapped_column(Date)
    fetched: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))

    # Populated by app/engines/data/upstox/instruments.py from Upstox's
    # NSE instrument master (matched on trading_symbol, ISIN cross-check).
    # NULL until that mapping job has run for this symbol.
    upstox_instrument_key: Mapped[str | None] = mapped_column(String)
