#!/usr/bin/env python3
"""One-time seed: the Streamlit project's static nifty_indices.py dict
(52 indices, ~3,648 constituent rows) -> Postgres india.indices +
india.index_constituents.

Also seeds the "F&O Stocks" synthetic 5th category (182 symbols from
nifty_indices.FNO_STOCKS) — old-dashboard parity. This isn't a real
index (no yfinance ticker; the old dashboard never showed a live value
for it either, just a static "F&O Stocks / 182" label) and it isn't a
key in NIFTY_INDICES, so all_index_names() doesn't cover it — added
explicitly below.

Not part of the SQLite migration script — nifty_indices.py was never a
database table, it's a hardcoded Python module. This script imports it
directly from the source project (read-only, no side effects at import
time — it's just a dict literal plus a few accessor functions) rather
than hand-transcribing 3,648 rows.

Usage:
    backend/.venv/bin/python scripts/seed_index_constituents.py \\
        --source-path "/path/to/scanner and delivery data"
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys

import psycopg

DEFAULT_DATABASE_URL = "postgresql://jovado:jovado_dev@localhost:5440/jovado"


def _load_nifty_indices(source_path: str):
    module_path = os.path.join(source_path, "nifty_indices.py")
    if not os.path.exists(module_path):
        raise SystemExit(f"nifty_indices.py not found at {module_path}")
    spec = importlib.util.spec_from_file_location("nifty_indices", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _normalize_database_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-path", required=True,
                         help="Path to the Streamlit dashboard project root "
                              "(the directory containing nifty_indices.py)")
    parser.add_argument("--database-url",
                         default=os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL))
    args = parser.parse_args()

    ni = _load_nifty_indices(args.source_path)
    database_url = _normalize_database_url(args.database_url)

    index_rows = []
    constituent_pairs = set()  # source dict has at least one duplicate
    # (index, symbol) entry (e.g. COALINDIA listed twice under "Nifty
    # Dividend Opportunities") — membership is boolean, so de-dupe rather
    # than weaken the (index_name, symbol) primary key.
    for name in ni.all_index_names():
        index_rows.append((name, ni.category_for(name), ni.ticker_for(name)))
        for symbol in ni.stocks_for(name):
            constituent_pairs.add((name, symbol))

    # F&O Stocks: not a NIFTY_INDICES key, so all_index_names() skips it —
    # add it explicitly the same way the old dashboard special-cased it
    # (category_for/stocks_for both already handle "F&O Stocks" by name).
    index_rows.append(("F&O Stocks", ni.category_for("F&O Stocks"), None))
    for symbol in ni.stocks_for("F&O Stocks"):
        constituent_pairs.add(("F&O Stocks", symbol))

    constituent_rows = sorted(constituent_pairs)

    print(f"Loaded {len(index_rows)} indices, {len(constituent_rows)} unique constituent "
          f"rows from {args.source_path}/nifty_indices.py")

    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE india.index_constituents")
            cur.execute("TRUNCATE TABLE india.indices")
            with cur.copy("COPY india.indices (index_name, category, ticker) FROM STDIN") as copy:
                for row in index_rows:
                    copy.write_row(row)
            with cur.copy("COPY india.index_constituents (index_name, symbol) FROM STDIN") as copy:
                for row in constituent_rows:
                    copy.write_row(row)
        conn.commit()

    print(f"Seeded india.indices ({len(index_rows)} rows) and "
          f"india.index_constituents ({len(constituent_rows)} rows)")


if __name__ == "__main__":
    main()
