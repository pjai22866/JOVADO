from sqlalchemy import Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MonthlyReturn(Base):
    """Per-symbol per-month historical return %. Raw seasonality source
    data; Seasonality endpoints aggregate (mean/median/win-rate) over this
    at request time."""

    __tablename__ = "monthly_returns"
    __table_args__ = {"schema": "india"}

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    month: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    ret_pct: Mapped[float | None] = mapped_column(Numeric)
