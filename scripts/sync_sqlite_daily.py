#!/usr/bin/env python3
"""Daily incremental sync: the old dashboard's SQLite nse.db -> JOVADO's
Postgres `india` schema, for prices/fo_candles/fo_oi/fii_dii (watermark-
based) plus monthly_returns (trailing-window, see below) — NOT
nse_symbols/sectors/bt_prices, which are genuinely static reference data.

This is an interim bridge, not JOVADO's final data architecture:
rather than build a second independent fetcher, this reuses the old
dashboard's already-proven, already-scheduled nse-fetch job
(com.jaimin.nse-fetch, 18:30 IST) as the actual data source and just
moves its output into Postgres. Watermark-based (per table: read
SQLite rows newer than whatever Postgres already has, upsert) — NOT a
TRUNCATE+reload like migrate_sqlite_to_postgres.py, which is the
one-time full migration this script is not a replacement for.

fo_oi/fii_dii remain supplemental legacy imports. JOVADO also writes
fo_oi directly from validated official NSE bhavcopies and fo_candles
from its independent Upstox job. PostgreSQL being ahead of the legacy
cache in those two F&O tables is therefore expected; being behind is
still a verification failure. Exact-session reference validation belongs
to the official importer and live readers, not this bridge watermark check.

monthly_returns does NOT use the watermark pattern above — see
sync_monthly_returns() for why a strict "newer than last synced" filter
is actively wrong for this table (confirmed in practice: RELIANCE's
2026-07 row was captured mid-month with a provisional yfinance bar and
stayed silently wrong in Postgres until a forced re-download corrected
it — a forward-only watermark would never have re-pulled that fix).

Usage:
    # Catch-up: close the current backlog gap (run once by hand),
    # verbose output + a source-vs-destination verification pass.
    backend/.venv/bin/python scripts/sync_sqlite_daily.py --catch-up

    # Normal daily sync (what the launchd job calls every evening)
    backend/.venv/bin/python scripts/sync_sqlite_daily.py
"""
from __future__ import annotations

import argparse
import logging
import os
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable

import psycopg

logger = logging.getLogger(__name__)

DEFAULT_SQLITE_PATH = "/Users/jaimin/Downloads/JAIMIN PYTHON/scanner and delivery data/data/nse.db"
DEFAULT_DATABASE_URL = "postgresql://jovado:jovado_dev@localhost:5440/jovado"


def _parse_iso_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _parse_iso_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _to_int(value) -> int | None:
    return int(value) if value is not None else None


def _passthrough(value):
    return value


@dataclass
class SyncSpec:
    sqlite_table: str
    pg_table: str  # schema-qualified, e.g. "india.prices"
    watermark_sqlite_col: str  # column in the SQLite SELECT, e.g. "DATE" or "ts"
    watermark_pg_col: str  # corresponding Postgres column
    watermark_parser: Callable  # parses the Postgres watermark into the string form used in the SQLite WHERE clause
    select_sql: str  # must select watermark_sqlite_col first, then the upsert columns in order
    upsert_columns: list[str]
    conflict_target: str  # "(col, col)" or "ON CONSTRAINT name"
    update_columns: list[str]  # subset of upsert_columns to overwrite on conflict
    transforms: list[Callable]  # one per SELECTed column, in order (watermark col first)


def _fmt_watermark(value) -> str:
    """SQLite stores DATE/ts as ISO text; format the Postgres watermark
    (a real date/datetime) back to a matching ISO string so a plain
    string WHERE-comparison sorts correctly."""
    return value.isoformat()


SPECS: dict[str, SyncSpec] = {
    "prices": SyncSpec(
        sqlite_table="prices",
        pg_table="india.prices",
        watermark_sqlite_col="DATE",
        watermark_pg_col="date",
        watermark_parser=_parse_iso_date,
        select_sql=(
            "SELECT DATE, symbol, open, high, low, close, volume, deliv_pct "
            "FROM prices WHERE DATE > ? ORDER BY DATE, symbol"
        ),
        upsert_columns=["date", "symbol", "open", "high", "low", "close", "volume", "deliv_pct"],
        conflict_target="(symbol, date)",
        update_columns=["open", "high", "low", "close", "volume", "deliv_pct"],
        transforms=[_parse_iso_date, _passthrough, _passthrough, _passthrough,
                    _passthrough, _passthrough, _to_int, _passthrough],
    ),
    "fo_candles": SyncSpec(
        sqlite_table="fo_candles",
        pg_table="india.fo_candles",
        watermark_sqlite_col="ts",
        watermark_pg_col="ts",
        watermark_parser=_parse_iso_datetime,
        select_sql=(
            "SELECT ts, symbol, timeframe, open, high, low, close, volume, oi "
            "FROM fo_candles WHERE ts > ? ORDER BY ts"
        ),
        upsert_columns=["ts", "symbol", "timeframe", "open", "high", "low", "close", "volume", "oi"],
        conflict_target="(symbol, timeframe, ts)",
        update_columns=["open", "high", "low", "close", "volume", "oi"],
        transforms=[_parse_iso_datetime, _passthrough, _passthrough, _passthrough,
                    _passthrough, _passthrough, _passthrough, _passthrough, _passthrough],
    ),
    "fo_oi": SyncSpec(
        sqlite_table="fo_oi",
        pg_table="india.fo_oi",
        watermark_sqlite_col="DATE",
        watermark_pg_col="date",
        watermark_parser=_parse_iso_date,
        select_sql=(
            "SELECT DATE, symbol, instrument, expiry, strike, option_type, "
            "oi, chg_oi, volume, close FROM fo_oi WHERE DATE > ? ORDER BY DATE"
        ),
        upsert_columns=["date", "symbol", "instrument", "expiry", "strike",
                         "option_type", "oi", "chg_oi", "volume", "close"],
        conflict_target="ON CONSTRAINT uq_india_fo_oi_natural_key",
        update_columns=["oi", "chg_oi", "volume", "close"],
        transforms=[_parse_iso_date, _passthrough, _passthrough, _parse_iso_date,
                    _passthrough, _passthrough, _to_int, _to_int, _to_int, _passthrough],
    ),
    "fii_dii": SyncSpec(
        sqlite_table="fii_dii",
        pg_table="india.fii_dii",
        watermark_sqlite_col="DATE",
        watermark_pg_col="date",
        watermark_parser=_parse_iso_date,
        select_sql=(
            "SELECT DATE, fii_buy, fii_sell, fii_net, dii_buy, dii_sell, dii_net "
            "FROM fii_dii WHERE DATE > ? ORDER BY DATE"
        ),
        upsert_columns=["date", "fii_buy", "fii_sell", "fii_net", "dii_buy", "dii_sell", "dii_net"],
        conflict_target="(date)",
        update_columns=["fii_buy", "fii_sell", "fii_net", "dii_buy", "dii_sell", "dii_net"],
        transforms=[_parse_iso_date, _passthrough, _passthrough, _passthrough,
                    _passthrough, _passthrough, _passthrough],
    ),
}

SYNC_ORDER = ["prices", "fo_candles", "fo_oi", "fii_dii"]

# How far back to re-sync monthly_returns every run. Covers the month a
# force-redownload (com.jaimin.monthly-returns-refresh, day 3 of each
# month) just corrected, plus a buffer — not the whole table, since only
# the trailing edge per symbol is ever provisional/correctable; older
# months are stable once written.
MONTHLY_RETURNS_TRAILING_MONTHS = 3


def _normalize_database_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://")


def _sqlite_connect(path: str) -> sqlite3.Connection:
    if not os.path.exists(path):
        raise SystemExit(f"SQLite file not found: {path}")
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _get_watermark(spec: SyncSpec, pconn: psycopg.Connection):
    with pconn.cursor() as cur:
        cur.execute(f"SELECT MAX({spec.watermark_pg_col}) FROM {spec.pg_table}")
        return cur.fetchone()[0]


def sync_table(name: str, spec: SyncSpec, sconn: sqlite3.Connection, pconn: psycopg.Connection) -> dict:
    watermark = _get_watermark(spec, pconn)
    # No existing rows (fresh DB) -> sync everything; sentinel value that
    # sorts before any real ISO date/datetime string.
    watermark_str = _fmt_watermark(watermark) if watermark is not None else "0000-01-01"

    scur = sconn.cursor()
    scur.execute(spec.select_sql, (watermark_str,))
    rows = scur.fetchall()

    if not rows:
        return {"table": name, "watermark_before": watermark, "rows_synced": 0, "new_watermark": watermark}

    col_list = ", ".join(spec.upsert_columns)
    placeholders = ", ".join(["%s"] * len(spec.upsert_columns))
    set_clause = ", ".join(f"{c} = EXCLUDED.{c}" for c in spec.update_columns)
    upsert_sql = (
        f"INSERT INTO {spec.pg_table} ({col_list}) VALUES ({placeholders}) "
        f"ON CONFLICT {spec.conflict_target} DO UPDATE SET {set_clause}"
    )

    with pconn.cursor() as pcur:
        for row in rows:
            transformed = tuple(fn(val) for fn, val in zip(spec.transforms, row))
            pcur.execute(upsert_sql, transformed)
    pconn.commit()

    new_watermark = transformed[0]  # watermark column is always first in upsert_columns
    return {"table": name, "watermark_before": watermark, "rows_synced": len(rows), "new_watermark": new_watermark}


def sync_monthly_returns(sconn: sqlite3.Connection, pconn: psycopg.Connection) -> dict:
    """monthly_returns doesn't fit the watermark-forward-only pattern above:
    download_history() (the source writer, in the sibling project's
    seasonality.py) can silently UPDATE an existing (symbol, year, month)
    row in place — it captures a provisional value for whatever month is
    still in progress at fetch time, and only overwrites it with the real
    closed-month value on a later re-download. A `WHERE watermark > last
    synced` filter would sync that provisional value once and then never
    look at that (year, month) again, permanently missing the correction.

    Fix: re-sync the trailing MONTHLY_RETURNS_TRAILING_MONTHS months for
    every symbol, every run, via UPSERT — cheap (a few thousand rows, not
    the millions prices/fo_candles have) and guarantees a correction from
    com.jaimin.monthly-returns-refresh (the monthly force-redownload job)
    reaches Postgres within one daily sync cycle instead of never.
    """
    cur_ym = date.today().year * 12 + date.today().month
    cutoff_ym = cur_ym - MONTHLY_RETURNS_TRAILING_MONTHS

    scur = sconn.cursor()
    scur.execute(
        "SELECT symbol, year, month, ret_pct FROM monthly_returns "
        "WHERE (year * 12 + month) > ? ORDER BY year, month, symbol",
        (cutoff_ym,),
    )
    rows = scur.fetchall()
    if not rows:
        return {
            "table": "monthly_returns", "rows_synced": 0,
            "watermark_before": f"trailing {MONTHLY_RETURNS_TRAILING_MONTHS}mo",
            "new_watermark": "no rows in window",
        }

    upsert_sql = (
        "INSERT INTO india.monthly_returns (symbol, year, month, ret_pct) "
        "VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (symbol, year, month) DO UPDATE SET ret_pct = EXCLUDED.ret_pct"
    )
    with pconn.cursor() as pcur:
        for row in rows:
            pcur.execute(upsert_sql, row)
    pconn.commit()

    today = date.today()
    return {
        "table": "monthly_returns", "rows_synced": len(rows),
        "watermark_before": f"trailing {MONTHLY_RETURNS_TRAILING_MONTHS}mo window",
        "new_watermark": f"re-upserted through {today.year}-{today.month:02d}",
    }


def sync_all(
    sconn: sqlite3.Connection,
    pconn: psycopg.Connection,
    *,
    skip_prices: bool = False,
    skip_monthly_returns: bool = False,
) -> list[dict]:
    results = [sync_table(name, SPECS[name], sconn, pconn) for name in SYNC_ORDER if not (skip_prices and name == "prices")]
    if not skip_monthly_returns:
        results.append(sync_monthly_returns(sconn, pconn))
    return results


def verify(sconn: sqlite3.Connection, pconn: psycopg.Connection, *, skip_prices: bool = False, skip_monthly_returns: bool = False) -> bool:
    """Source-vs-destination sanity check: latest value + row count per
    table, side by side. Row counts aren't required to match exactly
    (Postgres may have had corporate-action-driven differences since
    the original one-time migration) — this is a sanity read, not a
    hard assertion, so mismatches are reported, not raised."""
    print("\n=== Verification: source (SQLite) vs destination (Postgres) ===")
    all_dates_match = True
    for name in SYNC_ORDER:
        if skip_prices and name == "prices":
            continue
        spec = SPECS[name]
        s_latest = sconn.execute(f"SELECT MAX({spec.watermark_sqlite_col}) FROM {spec.sqlite_table}").fetchone()[0]
        s_count = sconn.execute(f"SELECT COUNT(*) FROM {spec.sqlite_table}").fetchone()[0]
        with pconn.cursor() as cur:
            cur.execute(f"SELECT MAX({spec.watermark_pg_col}), COUNT(*) FROM {spec.pg_table}")
            p_latest, p_count = cur.fetchone()

        s_latest_parsed = spec.watermark_parser(s_latest)
        # Canonical F&O data also comes from JOVADO's Upstox candle job and
        # validated NSE bhavcopy importer. A newer PostgreSQL watermark (or
        # an empty legacy cache) must not report a false source-sync gap.
        # This comparison does not establish current-session freshness.
        canonical_fno = name in {"fo_candles", "fo_oi"}
        dates_match = (
            s_latest_parsed is None or (p_latest is not None and p_latest >= s_latest_parsed)
            if canonical_fno else s_latest_parsed == p_latest
        )
        all_dates_match &= dates_match
        status_label = "OK" if dates_match else "GAP"
        if name == "fo_candles" and dates_match and p_latest != s_latest_parsed:
            status_label = "OK (UPSTOX NEWER)"
        elif name == "fo_oi" and dates_match and p_latest != s_latest_parsed:
            status_label = "OK (NSE NEWER)"
        print(
            f"  {name:12s} latest: sqlite={s_latest_parsed}  postgres={p_latest}  [{status_label}]  "
            f"| rows: sqlite={s_count:,}  postgres={p_count:,}"
        )

    # monthly_returns needs a VALUE check, not a presence/date check —
    # "same latest month present" doesn't prove the value is right, since
    # that's exactly the bug sync_monthly_returns() exists to close.
    if skip_monthly_returns:
        return all_dates_match
    cur_ym = date.today().year * 12 + date.today().month
    cutoff_ym = cur_ym - MONTHLY_RETURNS_TRAILING_MONTHS
    s_rows = {
        (r[0], r[1], r[2]): r[3]
        for r in sconn.execute(
            "SELECT symbol, year, month, ret_pct FROM monthly_returns WHERE (year * 12 + month) > ?",
            (cutoff_ym,),
        ).fetchall()
    }
    with pconn.cursor() as cur:
        cur.execute(
            "SELECT symbol, year, month, ret_pct FROM india.monthly_returns WHERE (year * 12 + month) > %s",
            (cutoff_ym,),
        )
        p_rows = {(r[0], r[1], r[2]): (float(r[3]) if r[3] is not None else None) for r in cur.fetchall()}
    mismatches = [
        k for k, v in s_rows.items()
        if k not in p_rows or (round(v, 2) if v is not None else None) != (round(p_rows[k], 2) if p_rows[k] is not None else None)
    ]
    mr_ok = len(mismatches) == 0
    all_dates_match &= mr_ok
    print(
        f"  {'monthly_returns':12s} trailing-window rows: sqlite={len(s_rows):,}  postgres={len(p_rows):,}  "
        f"value mismatches={len(mismatches)}  [{'OK' if mr_ok else 'MISMATCH'}]"
    )
    if mismatches:
        print(f"    sample mismatches (symbol, year, month): {mismatches[:5]}")

    return all_dates_match


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite-path", default=DEFAULT_SQLITE_PATH)
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL))
    parser.add_argument(
        "--catch-up", action="store_true",
        help="Verbose mode with a source-vs-destination verification pass at the end "
             "(for the one-time manual backlog close). Same sync logic either way — "
             "a watermark-based sync closes a 20-day gap exactly the same way it closes a 1-day one.",
    )
    parser.add_argument(
        "--verify", action="store_true",
        help="Run the same source-versus-destination verification after a normal incremental sync. "
             "Exits non-zero when a source table is still ahead, so an automated refresh cannot be marked fresh.",
    )
    parser.add_argument(
        "--skip-prices", action="store_true",
        help="Do not import or compare legacy cash prices. Use when a validated official NSE EOD batch already populated them.",
    )
    parser.add_argument(
        "--skip-monthly-returns", action="store_true",
        help="Do not copy legacy monthly returns. Use when JOVADO recomputes seasonality from canonical prices.",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    sconn = _sqlite_connect(args.sqlite_path)
    pconn = psycopg.connect(_normalize_database_url(args.database_url))

    try:
        results = sync_all(
            sconn, pconn,
            skip_prices=args.skip_prices,
            skip_monthly_returns=args.skip_monthly_returns,
        )

        if args.catch_up or args.verify:
            print("=== Catch-up sync results ===" if args.catch_up else "=== Daily sync verification ===")
            for r in results:
                print(f"  {r['table']:12s} {r['rows_synced']:>8,} rows synced "
                      f"(watermark {r['watermark_before']} -> {r['new_watermark']})")
            ok = verify(
                sconn, pconn,
                skip_prices=args.skip_prices,
                skip_monthly_returns=args.skip_monthly_returns,
            )
            print("\n" + ("ALL WATERMARKS CAUGHT UP" if ok else "GAP REMAINS — investigate before relying on this data"))
            if not ok:
                raise SystemExit(2)
        else:
            summary = {r["table"]: r["rows_synced"] for r in results}
            logger.info("daily sync complete: %s", summary)
            print(summary)
    finally:
        sconn.close()
        pconn.close()


if __name__ == "__main__":
    main()
