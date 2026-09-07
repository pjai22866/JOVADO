#!/usr/bin/env python3
"""One-time (re-runnable) mapping: india.indices.index_name -> Upstox
NSE_INDEX instrument_key, needed for get_live_index_values()'s primary
Upstox data path (app/engines/research/all_index.py).

Investigated live before writing this (the master prompt forbids
assuming coverage): fetched Upstox's real NSE instrument master and
found 139 NSE_INDEX/INDEX records. 29 of our 53 indices match by simple
normalized name; the other 23 (everything except the synthetic F&O
Stocks) need manual curation because Upstox abbreviates names
differently ("Nifty Infra" vs our "Nifty Infrastructure", trading
symbol "FINNIFTY"/name "Nifty Fin Service" vs our "Nifty Financial
Services") -- same kind of manual curation already accepted for the
yfinance tickers in nifty_indices.py, not new complexity.

Two entries below (EV & New Age Auto -> "Nifty EV", India Consumption
-> "Nifty Consumption") are lower-confidence matches -- the abbreviation
is aggressive enough that these weren't independently confirmed to be
the exact same underlying index, just the closest plausible name match.
Worth spot-checking their values against another source before trusting
them fully.

Usage:
    backend/.venv/bin/python scripts/seed_upstox_index_keys.py
"""
from __future__ import annotations

import argparse
import gzip
import json
import os

import httpx
import psycopg

NSE_INSTRUMENTS_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
DEFAULT_DATABASE_URL = "postgresql://jovado:jovado_dev@localhost:5440/jovado"

# index_name (india.indices) -> Upstox instrument_key, for the 23 names
# that don't match by simple normalization. F&O Stocks is deliberately
# absent -- it's a synthetic pseudo-index (182-stock basket, no price
# level of its own), not something to map to an Upstox instrument.
MANUAL_MAPPING = {
    "Nifty Consumer Durables": "NSE_INDEX|NIFTY CONSR DURBL",
    "Nifty Dividend Opportunities": "NSE_INDEX|Nifty Div Opps 50",
    "Nifty EV & New Age Auto": "NSE_INDEX|Nifty EV",  # lower confidence, see docstring
    "Nifty Financial Services": "NSE_INDEX|Nifty Fin Service",
    "Nifty India Consumption": "NSE_INDEX|Nifty Consumption",  # lower confidence, see docstring
    "Nifty India Defence": "NSE_INDEX|Nifty Ind Defence",
    "Nifty India Digital": "NSE_INDEX|NIFTY IND DIGITAL",
    "Nifty India Tourism": "NSE_INDEX|Nifty Ind Tourism",
    "Nifty Infrastructure": "NSE_INDEX|Nifty Infra",
    "Nifty Microcap 250": "NSE_INDEX|NIFTY MICROCAP250",
    "Nifty Midcap Select": "NSE_INDEX|NIFTY MID SELECT",
    "Nifty Midsmallcap 400": "NSE_INDEX|NIFTY MIDSML 400",
    "Nifty Midsmallcap400 Momentum Quality 100": "NSE_INDEX|NiftyMS400 MQ 100",
    "Nifty Non-Cyclical Consumer": "NSE_INDEX|Nifty NonCyc Cons",
    "Nifty Private Bank": "NSE_INDEX|Nifty Pvt Bank",
    "Nifty Services Sector": "NSE_INDEX|Nifty Serv Sector",
    "Nifty Smallcap 100": "NSE_INDEX|NIFTY SMLCAP 100",
    "Nifty Smallcap 250": "NSE_INDEX|NIFTY SMLCAP 250",
    "Nifty Smallcap 50": "NSE_INDEX|NIFTY SMLCAP 50",
    "Nifty Total Market": "NSE_INDEX|NIFTY TOTAL MKT",
    "Nifty100 Equal Weight": "NSE_INDEX|NIFTY100 EQL Wgt",
    "Nifty100 Low Volatility 30": "NSE_INDEX|NIFTY100 LowVol30",
    "Nifty200 Momentum 30": "NSE_INDEX|Nifty200Momentm30",
}


def _norm(s: str) -> str:
    return s.upper().replace("&", "AND").replace("-", " ").replace("  ", " ").strip()


def _fetch_index_instruments() -> dict[str, str]:
    """normalized(name or trading_symbol) -> instrument_key, for every
    Upstox NSE_INDEX/INDEX record."""
    response = httpx.get(NSE_INSTRUMENTS_URL, timeout=60.0)
    response.raise_for_status()
    records = json.loads(gzip.decompress(response.content))
    by_norm: dict[str, str] = {}
    for rec in records:
        if rec.get("segment") != "NSE_INDEX" or rec.get("instrument_type") != "INDEX":
            continue
        key = rec["instrument_key"]
        for candidate in (rec.get("name", ""), rec.get("trading_symbol", "")):
            by_norm.setdefault(_norm(candidate), key)
    return by_norm


def _normalize_database_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL))
    args = parser.parse_args()
    database_url = _normalize_database_url(args.database_url)

    by_norm = _fetch_index_instruments()
    print(f"Fetched {len(by_norm)} normalized Upstox NSE_INDEX name/symbol entries")

    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT index_name FROM india.indices ORDER BY index_name")
            our_names = [r[0] for r in cur.fetchall()]

            matched, unmatched = [], []
            for name in our_names:
                if name in MANUAL_MAPPING:
                    matched.append((name, MANUAL_MAPPING[name]))
                    continue
                key = by_norm.get(_norm(name))
                if key:
                    matched.append((name, key))
                else:
                    unmatched.append(name)

            for name, key in matched:
                cur.execute(
                    "UPDATE india.indices SET upstox_instrument_key = %s WHERE index_name = %s",
                    (key, name),
                )
        conn.commit()

    print(f"Mapped {len(matched)}/{len(our_names)} indices to an Upstox instrument_key")
    if unmatched:
        print(f"Unmapped ({len(unmatched)}), staying on the yfinance/cache fallback path:")
        for name in unmatched:
            print(" ", name)


if __name__ == "__main__":
    main()
