"""One-time/refreshable mapping: india.nse_symbols.symbol -> Upstox
instrument_key, needed because Upstox's historical/live candle APIs key
on instrument_key (e.g. "NSE_EQ|INE002A01018"), not the trading symbol.

Source: Upstox's downloadable NSE instrument master (gzip JSON), verified
live before writing this -- record shape confirmed for real (e.g.
RELIANCE -> segment "NSE_EQ", instrument_type "EQ", trading_symbol
"RELIANCE", instrument_key "NSE_EQ|INE002A01018"). Matched purely on
trading_symbol == nse_symbols.symbol; nse_symbols has no ISIN column to
cross-check against, so unmatched symbols are reported rather than
guessed at.
"""
from __future__ import annotations

import gzip
import json
import logging

import httpx
from sqlalchemy import text

from app.db.base import engine

logger = logging.getLogger(__name__)

NSE_INSTRUMENTS_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"


def _download_nse_instrument_records() -> list[dict]:
    """Download one current master snapshot for an explicit refresh job."""
    response = httpx.get(NSE_INSTRUMENTS_URL, timeout=60.0)
    response.raise_for_status()
    records = json.loads(gzip.decompress(response.content))
    if not isinstance(records, list):
        raise ValueError("Upstox NSE instrument master did not contain a record list")
    return records


def fetch_nse_equity_instruments() -> dict[str, str]:
    """trading_symbol -> instrument_key, for NSE cash-market equities only."""
    records = _download_nse_instrument_records()
    return {
        r["trading_symbol"]: r["instrument_key"]
        for r in records
        if r.get("segment") == "NSE_EQ" and r.get("instrument_type") == "EQ"
    }


def fetch_nse_index_instruments() -> dict[str, str]:
    """Exact index names from the provider master; no guessed instrument keys."""
    records = _download_nse_instrument_records()
    return {str(r.get("trading_symbol") or r.get("name")).upper(): r["instrument_key"]
            for r in records if r.get("segment") == "NSE_INDEX"}


def fetch_nse_fno_underlying_symbols() -> set[str]:
    """Current NSE F&O equity underlyings from Upstox's BOD JSON master.

    This is an eligibility/reference lookup only.  It does not fetch quotes,
    option chains, OI, signals, or inherited Quantora calculations.
    """
    records = _download_nse_instrument_records()
    return {
        str(record["underlying_symbol"]).strip().upper()
        for record in records
        if record.get("segment") == "NSE_FO"
        and record.get("underlying_type") == "EQUITY"
        and record.get("underlying_symbol")
    }


def fetch_nse_fno_underlying_instrument_keys() -> dict[str, str]:
    """Return only provider-confirmed F&O equity underlyings and EQ keys.

    Both eligibility and the candle instrument key come from the same BOD
    Upstox master snapshot. That prevents an old local F&O list or a guessed
    key from silently introducing an extra symbol into the refresh universe.
    """
    records = _download_nse_instrument_records()
    equity_keys = {
        str(record["trading_symbol"]).strip().upper(): str(record["instrument_key"])
        for record in records
        if record.get("segment") == "NSE_EQ"
        and record.get("instrument_type") == "EQ"
        and record.get("trading_symbol")
        and record.get("instrument_key")
    }
    fno_underlyings = {
        str(record["underlying_symbol"]).strip().upper()
        for record in records
        if record.get("segment") == "NSE_FO"
        and record.get("underlying_type") == "EQUITY"
        and record.get("underlying_symbol")
    }
    return {
        symbol: equity_keys[symbol]
        for symbol in sorted(fno_underlyings)
        if symbol in equity_keys
    }


def map_instrument_keys() -> dict:
    instruments = fetch_nse_equity_instruments()

    with engine.connect() as con:
        symbols = [r[0] for r in con.execute(text("SELECT symbol FROM india.nse_symbols")).fetchall()]

    matched = {s: instruments[s] for s in symbols if s in instruments}
    unmatched = [s for s in symbols if s not in instruments]

    with engine.begin() as con:
        for symbol, instrument_key in matched.items():
            con.execute(
                text(
                    "UPDATE india.nse_symbols SET upstox_instrument_key = :key WHERE symbol = :symbol"
                ),
                {"key": instrument_key, "symbol": symbol},
            )

    summary = {"total_symbols": len(symbols), "matched": len(matched), "unmatched": unmatched}
    logger.info(
        "upstox instrument mapping: %d/%d symbols matched (%d unmatched)",
        len(matched), len(symbols), len(unmatched),
    )
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(map_instrument_keys())
