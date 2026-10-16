"""Seasonality engine logic: 12-month avg/median/win-rate summary per
symbol. Postgres equivalent of the Streamlit project's
seasonality.py::get_stock_seasonality — raw yearly returns are stored in
india.monthly_returns (migrated from SQLite), this aggregates them at
request time exactly like the original did.
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date

import pandas as pd
from sqlalchemy import text

from app.db.base import engine


MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def get_master_history_through() -> date | None:
    """Return the final calendar day included in master seasonal history.

    All Seasonality surfaces use this value alongside the same completed-month
    predicate.  Keeping it here makes the cutoff visible and prevents a
    Profile card, the Seasonality workspace, and a research ribbon from
    silently describing different historical windows.
    """
    with engine.connect() as con:
        record = con.execute(
            text(
                """
                SELECT MAX(MAKE_DATE(year, month, 1)) AS latest_month
                FROM india.monthly_returns
                WHERE (year, month) < (
                    EXTRACT(YEAR FROM CURRENT_DATE)::integer,
                    EXTRACT(MONTH FROM CURRENT_DATE)::integer
                )
                """
            )
        ).mappings().one()
    latest_month = record["latest_month"]
    if latest_month is None:
        return None
    return date(latest_month.year, latest_month.month, monthrange(latest_month.year, latest_month.month)[1])


def get_stock_seasonality(symbol: str) -> list[dict]:
    """All 12 months' avg/median return and win-rate for one symbol."""
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                """
                SELECT month, ret_pct
                FROM india.monthly_returns
                WHERE symbol = :symbol
                  AND (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)
                """
            ),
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


def get_seasonality_workspace(
    *,
    month: int,
    direction: str = "positive",
    min_years: int = 5,
    min_win_rate: float = 50.0,
    min_average_return: float = 0.0,
    limit: int = 100,
) -> dict:
    """Rank the full stored universe for one calendar month.

    This is the database-backed equivalent of the old Streamlit
    ``scan_seasonality`` view.  It deliberately reads only completed monthly
    observations from the JOVADO master table; it does not fetch a second,
    competing data source when the user opens the page.
    """
    if month not in range(1, 13):
        raise ValueError("month must be between 1 and 12")
    if direction not in {"positive", "negative"}:
        raise ValueError("direction must be positive or negative")

    min_years = max(1, min(int(min_years), 50))
    min_win_rate = max(0.0, min(float(min_win_rate), 100.0))
    min_average_return = max(0.0, min(float(min_average_return), 100.0))
    limit = max(1, min(int(limit), 250))

    with engine.connect() as con:
        coverage = con.execute(
            text(
                """
                SELECT COUNT(*) AS observations,
                       COUNT(DISTINCT symbol) AS symbols,
                       MIN(year) AS first_year,
                       MAX(year) AS last_year
                FROM india.monthly_returns
                WHERE (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)
                """
            )
        ).mappings().one()
        rows = con.execute(
            text(
                """
                SELECT symbol,
                       COUNT(ret_pct)::integer AS years,
                       ROUND(AVG(ret_pct), 2) AS avg_return,
                       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ret_pct)::numeric, 2) AS median_return,
                       ROUND(100.0 * AVG(CASE WHEN ret_pct > 0 THEN 1 ELSE 0 END), 1) AS win_rate,
                       ROUND(MIN(ret_pct), 2) AS worst_return,
                       ROUND(MAX(ret_pct), 2) AS best_return,
                       ROUND(STDDEV_POP(ret_pct), 2) AS volatility
                FROM india.monthly_returns
                WHERE month = :month
                  AND (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)
                GROUP BY symbol
                HAVING COUNT(ret_pct) >= :min_years
                ORDER BY symbol
                """
            ),
            {"month": month, "min_years": min_years},
        ).mappings().all()

    candidates: list[dict] = []
    for record in rows:
        row = {key: (float(value) if key not in {"symbol", "years"} and value is not None else value) for key, value in dict(record).items()}
        row["years"] = int(row["years"])
        if direction == "positive":
            matches = row["avg_return"] >= min_average_return and row["win_rate"] >= min_win_rate
            sort_key = (-row["avg_return"], -row["win_rate"], -row["years"], str(row["symbol"]))
        else:
            # A weak seasonal month is useful as a caution list: a negative
            # average plus a low positive-frequency is required, not merely a
            # single poor historical return.
            matches = row["avg_return"] <= -min_average_return and row["win_rate"] <= (100.0 - min_win_rate)
            sort_key = (row["avg_return"], row["win_rate"], -row["years"], str(row["symbol"]))
        if matches:
            candidates.append((sort_key, row))

    candidates.sort(key=lambda item: item[0])
    history_through = get_master_history_through()
    return {
        "month": month,
        "month_name": MONTH_NAMES[month - 1],
        "direction": direction,
        "filters": {
            "min_years": min_years,
            "min_win_rate": min_win_rate,
            "min_average_return": min_average_return,
        },
        "coverage": {
            "observations": int(coverage["observations"] or 0),
            "symbols": int(coverage["symbols"] or 0),
            "first_year": int(coverage["first_year"]) if coverage["first_year"] is not None else None,
            "last_year": int(coverage["last_year"]) if coverage["last_year"] is not None else None,
            "history_through": history_through.isoformat() if history_through else None,
        },
        "matches": [row for _, row in candidates[:limit]],
        "match_count": len(candidates),
    }
