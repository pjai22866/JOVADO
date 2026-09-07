#!/usr/bin/env python3
"""One-time migration: Streamlit dashboard's SQLite nse.db -> JOVADO's
Postgres `india` schema.

Source is opened read-only; the Streamlit dashboard's data/nse.db is never
modified by this script. Destination tables must already exist (run the
Alembic migrations in backend/ first — this script only moves rows, it
never creates schema).

Each table is TRUNCATEd then bulk-loaded via COPY, so a failed run is safe
to simply re-run (the whole script, or a --tables subset covering just the
tables that didn't finish) without producing duplicates.

Usage:
    backend/.venv/bin/python scripts/migrate_sqlite_to_postgres.py \\
        --sqlite-path "/path/to/data/nse.db"

    # Re-run just the tables that failed partway through:
    backend/.venv/bin/python scripts/migrate_sqlite_to_postgres.py \\
        --sqlite-path "/path/to/data/nse.db" --tables fo_oi,fii_dii

    # Validate an already-completed migration without touching data:
    backend/.venv/bin/python scripts/migrate_sqlite_to_postgres.py \\
        --sqlite-path "/path/to/data/nse.db" --validate-only

Explicitly OUT of scope (not migrated by this script):
  - watchlist, journal, alerts, settings, tg_config: the Streamlit
    dashboard's own non-regenerable user data. Stays in the old dashboard.
  - verdict_cache: doesn't exist in SQLite. First populated by JOVADO's
    daily verdict-recompute job after cutover.
  - index_constituents: not sourced from SQLite. Comes from the Streamlit
    project's nifty_indices.py static dict — a separate seed-data task.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable, Iterable

import psycopg

DEFAULT_DATABASE_URL = "postgresql://jovado:jovado_dev@localhost:5440/jovado"
BATCH_SIZE = 20_000

# NSE's `listed` date format is 'DD-MON-YYYY' (e.g. '06-OCT-2008') with an
# uppercase 3-letter English month abbreviation. Mapped by hand instead of
# relying on datetime.strptime's locale-dependent %b, so this doesn't break
# on a machine/container with a different locale.
_MONTH_ABBR = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}


def _parse_nse_listed_date(value: str | None) -> date | None:
    if not value:
        return None
    day_s, mon_s, year_s = value.split("-")
    return date(int(year_s), _MONTH_ABBR[mon_s.upper()], int(day_s))


def _parse_iso_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _parse_iso_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _to_int(value) -> int | None:
    return int(value) if value is not None else None


def _passthrough(value):
    return value


@dataclass
class TableSpec:
    sqlite_table: str
    pg_table: str  # schema-qualified, e.g. "india.prices"
    select_sql: str
    dest_columns: list[str]
    # one transform fn per dest column, applied in order to the SQLite row tuple
    transforms: list[Callable]


TABLES: dict[str, TableSpec] = {
    "nse_symbols": TableSpec(
        sqlite_table="nse_symbols",
        pg_table="india.nse_symbols",
        select_sql="SELECT symbol, name, series, listed, fetched FROM nse_symbols",
        dest_columns=["symbol", "name", "series", "listed", "fetched"],
        transforms=[_passthrough, _passthrough, _passthrough,
                    _parse_nse_listed_date, _parse_iso_datetime],
    ),
    "sectors": TableSpec(
        sqlite_table="sectors",
        pg_table="india.sectors",
        select_sql="SELECT symbol, sector, industry FROM sectors",
        dest_columns=["symbol", "sector", "industry"],
        transforms=[_passthrough, _passthrough, _passthrough],
    ),
    "prices": TableSpec(
        sqlite_table="prices",
        pg_table="india.prices",
        select_sql=(
            "SELECT symbol, DATE, open, high, low, close, volume, deliv_pct "
            "FROM prices ORDER BY symbol, DATE"
        ),
        dest_columns=["symbol", "date", "open", "high", "low", "close",
                      "volume", "deliv_pct"],
        transforms=[_passthrough, _parse_iso_date, _passthrough, _passthrough,
                    _passthrough, _passthrough, _to_int, _passthrough],
    ),
    "bt_prices": TableSpec(
        sqlite_table="bt_prices",
        pg_table="india.bt_prices",
        select_sql=(
            "SELECT symbol, DATE, open, high, low, close, volume "
            "FROM bt_prices ORDER BY symbol, DATE"
        ),
        dest_columns=["symbol", "date", "open", "high", "low", "close", "volume"],
        transforms=[_passthrough, _parse_iso_date, _passthrough, _passthrough,
                    _passthrough, _passthrough, _to_int],
    ),
    "monthly_returns": TableSpec(
        sqlite_table="monthly_returns",
        pg_table="india.monthly_returns",
        select_sql="SELECT symbol, year, month, ret_pct FROM monthly_returns",
        dest_columns=["symbol", "year", "month", "ret_pct"],
        transforms=[_passthrough, _passthrough, _passthrough, _passthrough],
    ),
    "fo_oi": TableSpec(
        sqlite_table="fo_oi",
        pg_table="india.fo_oi",
        select_sql=(
            "SELECT DATE, symbol, instrument, expiry, strike, option_type, "
            "oi, chg_oi, volume, close FROM fo_oi"
        ),
        # `id` is a Postgres-side identity/serial column (added in migration
        # ebf4d396698d) — deliberately not in dest_columns, Postgres assigns it.
        dest_columns=["date", "symbol", "instrument", "expiry", "strike",
                      "option_type", "oi", "chg_oi", "volume", "close"],
        transforms=[_parse_iso_date, _passthrough, _passthrough, _parse_iso_date,
                    _passthrough, _passthrough, _to_int, _to_int, _to_int,
                    _passthrough],
    ),
    "fo_candles": TableSpec(
        sqlite_table="fo_candles",
        pg_table="india.fo_candles",
        select_sql=(
            "SELECT symbol, timeframe, ts, open, high, low, close, volume, oi "
            "FROM fo_candles"
        ),
        dest_columns=["symbol", "timeframe", "ts", "open", "high", "low",
                      "close", "volume", "oi"],
        transforms=[_passthrough, _passthrough, _parse_iso_datetime,
                    _passthrough, _passthrough, _passthrough, _passthrough,
                    _passthrough, _passthrough],
    ),
    "fii_dii": TableSpec(
        sqlite_table="fii_dii",
        pg_table="india.fii_dii",
        select_sql=(
            "SELECT DATE, fii_buy, fii_sell, fii_net, dii_buy, dii_sell, dii_net "
            "FROM fii_dii"
        ),
        dest_columns=["date", "fii_buy", "fii_sell", "fii_net", "dii_buy",
                      "dii_sell", "dii_net"],
        transforms=[_parse_iso_date, _passthrough, _passthrough, _passthrough,
                    _passthrough, _passthrough, _passthrough],
    ),
}

# Load order matters for logical consistency even though there are no FKs.
LOAD_ORDER = ["nse_symbols", "sectors", "prices", "bt_prices",
              "monthly_returns", "fo_oi", "fo_candles", "fii_dii"]


def _normalize_database_url(url: str) -> str:
    # Accept a SQLAlchemy-style URL (postgresql+psycopg://...) transparently;
    # psycopg.connect() wants a plain postgresql:// DSN.
    return url.replace("postgresql+psycopg://", "postgresql://")


def _sqlite_connect(path: str) -> sqlite3.Connection:
    if not os.path.exists(path):
        raise SystemExit(f"SQLite file not found: {path}")
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def migrate_table(spec: TableSpec, sconn: sqlite3.Connection,
                   pconn: psycopg.Connection) -> int:
    scur = sconn.cursor()
    scur.execute(spec.select_sql)

    pcur = pconn.cursor()
    pcur.execute(f"TRUNCATE TABLE {spec.pg_table}")

    total = 0
    col_list = ", ".join(spec.dest_columns)
    with pcur.copy(f"COPY {spec.pg_table} ({col_list}) FROM STDIN") as copy:
        while True:
            rows = scur.fetchmany(BATCH_SIZE)
            if not rows:
                break
            for row in rows:
                transformed = tuple(
                    fn(val) for fn, val in zip(spec.transforms, row)
                )
                copy.write_row(transformed)
            total += len(rows)
            print(f"  {spec.sqlite_table}: {total:,} rows", end="\r")
    pconn.commit()
    print(f"  {spec.sqlite_table}: {total:,} rows loaded" + " " * 10)
    return total


def validate(spec: TableSpec, sconn: sqlite3.Connection,
             pconn: psycopg.Connection) -> bool:
    scount = sconn.execute(f"SELECT COUNT(*) FROM {spec.sqlite_table}").fetchone()[0]
    pcount = pconn.execute(f"SELECT COUNT(*) FROM {spec.pg_table}").fetchone()[0]
    ok = scount == pcount
    status = "OK" if ok else "MISMATCH"
    print(f"  {spec.sqlite_table:18s} sqlite={scount:>10,}  postgres={pcount:>10,}  [{status}]")
    return ok


def spot_check(sconn: sqlite3.Connection, pconn: psycopg.Connection) -> None:
    print("\nSpot check: latest `prices` row per source vs dest, first symbol alphabetically")
    row = sconn.execute(
        "SELECT symbol, DATE, close, deliv_pct FROM prices "
        "WHERE symbol = (SELECT MIN(symbol) FROM prices) "
        "ORDER BY DATE DESC LIMIT 1"
    ).fetchone()
    if not row:
        print("  (prices table empty in source, skipping)")
        return
    symbol, sdate, sclose, sdeliv = row
    prow = pconn.execute(
        "SELECT close, deliv_pct FROM india.prices WHERE symbol=%s AND date=%s",
        (symbol, sdate),
    ).fetchone()
    print(f"  {symbol} {sdate}: sqlite close={sclose} deliv_pct={sdeliv}")
    if prow is None:
        print("  -> NOT FOUND in postgres [MISMATCH]")
    else:
        pclose, pdeliv = prow
        ok = float(pclose) == float(sclose) and (
            (sdeliv is None and pdeliv is None) or float(pdeliv) == float(sdeliv)
        )
        print(f"  -> postgres close={pclose} deliv_pct={pdeliv} [{'OK' if ok else 'MISMATCH'}]")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite-path", required=True,
                         help="Path to the Streamlit dashboard's data/nse.db")
    parser.add_argument("--database-url",
                         default=os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL))
    parser.add_argument("--tables", default=",".join(LOAD_ORDER),
                         help="Comma-separated subset of tables to migrate")
    parser.add_argument("--validate-only", action="store_true",
                         help="Skip loading; only run the row-count + spot-check pass")
    args = parser.parse_args()

    tables = [t.strip() for t in args.tables.split(",") if t.strip()]
    unknown = set(tables) - set(TABLES)
    if unknown:
        raise SystemExit(f"Unknown table(s): {', '.join(sorted(unknown))}")
    # Preserve LOAD_ORDER regardless of the order given on the CLI.
    tables = [t for t in LOAD_ORDER if t in tables]

    database_url = _normalize_database_url(args.database_url)
    sconn = _sqlite_connect(args.sqlite_path)
    pconn = psycopg.connect(database_url)

    try:
        if not args.validate_only:
            print(f"Migrating {len(tables)} table(s): {', '.join(tables)}\n")
            for name in tables:
                migrate_table(TABLES[name], sconn, pconn)

        print("\nValidation (row-count parity):")
        all_ok = True
        for name in tables:
            all_ok &= validate(TABLES[name], sconn, pconn)

        if "prices" in tables:
            spot_check(sconn, pconn)

        print("\n" + ("ALL CHECKS PASSED" if all_ok else "ROW-COUNT MISMATCH DETECTED — investigate before relying on this data"))
        sys.exit(0 if all_ok else 1)
    finally:
        sconn.close()
        pconn.close()


if __name__ == "__main__":
    main()
