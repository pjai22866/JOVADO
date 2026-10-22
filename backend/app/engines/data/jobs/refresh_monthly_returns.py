"""Keep the Seasonality master history current from JOVADO daily prices.

Legacy monthly-return rows are preserved as historical evidence.  This job
only inserts a missing, *completed* calendar month, using the same basis as
the research-v2 seasonality contract: previous trading-session close to the
last completed close of the month.  The currently forming month is never
written, even when the daily pipeline runs after market close.
"""
from __future__ import annotations

import argparse
from datetime import date

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.monthly_returns import MonthlyReturn


DEFAULT_LOOKBACK_MONTHS = 18


def _month_start(value: date) -> date:
    return value.replace(day=1)


def _previous_month_start(value: date) -> date:
    return date(value.year - 1, 12, 1) if value.month == 1 else date(value.year, value.month - 1, 1)


def completed_month_starts(source_through: date, *, months_back: int = DEFAULT_LOOKBACK_MONTHS) -> list[date]:
    """Recent months that are unquestionably finished as of ``source_through``.

    If price data is through 17 October, September is the latest eligible
    monthly observation.  October is deliberately held back until a later
    run in November, so partial months can never contaminate win-rate history.
    """
    count = max(1, int(months_back))
    latest = _previous_month_start(_month_start(source_through))
    months: list[date] = []
    current = latest
    for _ in range(count):
        months.append(current)
        current = _previous_month_start(current)
    return months


_MONTH_ROWS_SQL = text(
    """
    WITH month_end AS (
        SELECT DISTINCT ON (p.symbol)
               p.symbol, p.date, p.close
        FROM india.prices AS p
        WHERE p.date >= :month_start
          AND p.date < :next_month_start
          AND p.close IS NOT NULL
        ORDER BY p.symbol, p.date DESC
    ), completed AS (
        SELECT e.symbol,
               EXTRACT(YEAR FROM e.date)::integer AS year,
               EXTRACT(MONTH FROM e.date)::integer AS month,
               ROUND(((e.close / prior.close) - 1) * 100, 4) AS ret_pct
        FROM month_end AS e
        JOIN LATERAL (
            SELECT p.close
            FROM india.prices AS p
            WHERE p.symbol = e.symbol
              AND p.date < :month_start
              AND p.close IS NOT NULL
            ORDER BY p.date DESC
            LIMIT 1
        ) AS prior ON TRUE
        WHERE prior.close <> 0
          AND e.date = (SELECT MAX(date) FROM india.prices WHERE date >= :month_start AND date < :next_month_start)
          AND EXISTS (
              SELECT 1 FROM india.prices p WHERE p.symbol=e.symbol
                AND p.date=(SELECT MAX(date) FROM india.prices WHERE date < :month_start)
          )
    )
    SELECT c.symbol, c.year, c.month, c.ret_pct
    FROM completed AS c
    WHERE NOT EXISTS (
        SELECT 1
        FROM india.monthly_returns AS existing
        WHERE existing.symbol = c.symbol
          AND existing.year = c.year
          AND existing.month = c.month
    )
    ORDER BY c.symbol
    """
)


def _next_month_start(value: date) -> date:
    return date(value.year + 1, 1, 1) if value.month == 12 else date(value.year, value.month + 1, 1)


def refresh_monthly_returns(
    *, source_through: date, months_back: int = DEFAULT_LOOKBACK_MONTHS, dry_run: bool = False,
) -> dict:
    """Insert missing monthly observations derived from the local price store.

    ``ON CONFLICT DO NOTHING`` is intentional.  It protects older imported
    history and makes daily runs idempotent; only a later explicit historical
    repair should rewrite a previously stored month.
    """
    months = completed_month_starts(source_through, months_back=months_back)
    seen = inserted = 0
    eligible = months[0]
    for month_start in months:
        params = {"month_start": month_start, "next_month_start": _next_month_start(month_start)}
        with engine.begin() as connection:
            rows = [dict(row) for row in connection.execute(_MONTH_ROWS_SQL, params).mappings().all()]
            seen += len(rows)
            if not rows or dry_run:
                continue
            statement = (
                pg_insert(MonthlyReturn)
                .values(rows)
                .on_conflict_do_nothing(index_elements=["symbol", "year", "month"])
                .returning(MonthlyReturn.symbol)
            )
            inserted += len(connection.execute(statement).fetchall())

    return {
        "status": "READY",
        "source_through": source_through.isoformat(),
        "latest_completed_month": eligible.isoformat(),
        "months_checked": len(months),
        "missing_observations_found": seen,
        "inserted": 0 if dry_run else inserted,
        "dry_run": dry_run,
        "return_basis": "previous_trading_close_to_month_end_close",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Refresh completed monthly Seasonality returns from JOVADO prices.")
    parser.add_argument("--source-through", type=date.fromisoformat, default=date.today())
    parser.add_argument("--months-back", type=int, default=DEFAULT_LOOKBACK_MONTHS)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    print(refresh_monthly_returns(source_through=args.source_through, months_back=args.months_back, dry_run=args.dry_run))
