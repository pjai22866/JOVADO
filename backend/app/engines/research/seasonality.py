"""Seasonality engine logic: 12-month avg/median/win-rate summary per
symbol. Postgres equivalent of the Streamlit project's
seasonality.py::get_stock_seasonality — raw yearly returns are stored in
india.monthly_returns (migrated from SQLite), this aggregates them at
request time exactly like the original did.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import text

from app.db.base import engine


MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def get_stock_seasonality(symbol: str) -> list[dict]:
    """All 12 months' avg/median return and win-rate for one symbol."""
    with engine.connect() as con:
        df = pd.read_sql(
            text("SELECT month, ret_pct FROM india.monthly_returns WHERE symbol=:symbol"),
            con, params={"symbol": symbol})
    if len(df) == 0:
        return []
    summary = df.groupby("month").agg(
        avg_return=("ret_pct", "mean"),
        median_return=("ret_pct", "median"),
        win_rate=("ret_pct", lambda x: float((x > 0).sum()) / len(x) * 100),
        years=("ret_pct", "count"),
    ).round(2).reset_index()
    summary["month_name"] = summary["month"].apply(lambda m: MONTH_NAMES[m - 1])
    return summary.to_dict("records")
