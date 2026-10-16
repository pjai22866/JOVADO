"""One-time safe import of legacy Streamlit seasonality history.

The old SQLite database is evidence for historical observations only.  The
current JOVADO PostgreSQL record wins whenever both sources already hold the
same symbol/year/month.  This lets the live JOVADO price pipeline remain the
single source of truth for recent data while filling the missing older years.

Usage (run from backend):
    PYTHONPATH=. python -m app.engines.data.jobs.import_legacy_monthly_returns \
      --sqlite-path "/absolute/path/to/nse.db"
"""
from __future__ import annotations

import argparse
import math
import sqlite3
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.monthly_returns import MonthlyReturn

BATCH_SIZE = 5_000


def _validated_rows(sqlite_path: Path) -> Iterator[dict]:
    """Yield only valid raw monthly-return observations from a read-only DB."""
    source_uri = f"file:{sqlite_path}?mode=ro"
    with sqlite3.connect(source_uri, uri=True) as source:
        cursor = source.execute(
            "SELECT symbol, year, month, ret_pct FROM monthly_returns ORDER BY symbol, year, month"
        )
        for symbol, year, month, ret_pct in cursor:
            normalized = str(symbol or "").strip().upper()
            try:
                parsed_year, parsed_month = int(year), int(month)
                parsed_return = float(ret_pct)
            except (TypeError, ValueError):
                continue
            if not normalized or not 1900 <= parsed_year <= 2200 or not 1 <= parsed_month <= 12 or not math.isfinite(parsed_return):
                continue
            yield {
                "symbol": normalized,
                "year": parsed_year,
                "month": parsed_month,
                "ret_pct": parsed_return,
            }


def _batches(rows: Iterator[dict], size: int = BATCH_SIZE) -> Iterator[list[dict]]:
    batch: list[dict] = []
    for row in rows:
        batch.append(row)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def import_legacy_monthly_returns(sqlite_path: str | Path, *, dry_run: bool = False) -> dict:
    """Fill missing JOVADO history without overwriting current master rows."""
    path = Path(sqlite_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Legacy SQLite database was not found: {path}")

    seen = inserted = skipped = 0
    for batch in _batches(_validated_rows(path)):
        seen += len(batch)
        if dry_run:
            continue
        statement = (
            pg_insert(MonthlyReturn)
            .values(batch)
            .on_conflict_do_nothing(index_elements=["symbol", "year", "month"])
            # psycopg may report ``-1`` for a batched INSERT rowcount.  The
            # returned primary keys make the import summary truthful on both
            # drivers instead of mistakenly saying every row was preserved.
            .returning(MonthlyReturn.symbol)
        )
        with engine.begin() as connection:
            result = connection.execute(statement)
            added = len(result.fetchall())
        inserted += added
        skipped += len(batch) - added

    return {
        "source": str(path),
        "rows_read": seen,
        "inserted": 0 if dry_run else inserted,
        "existing_preserved": 0 if dry_run else skipped,
        "dry_run": dry_run,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import legacy monthly seasonality history into JOVADO.")
    parser.add_argument("--sqlite-path", required=True, help="Absolute path to the legacy nse.db SQLite file")
    parser.add_argument("--dry-run", action="store_true", help="Validate and count source records without writing")
    args = parser.parse_args()
    print(import_legacy_monthly_returns(args.sqlite_path, dry_run=args.dry_run))
