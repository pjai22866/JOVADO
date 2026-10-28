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
CASH_SERIES = frozenset({'EQ','BE','BZ','SM','ST','SZ','IV','RR','IT'})


def cash_instrument_mapping(records: list[dict]) -> dict[str,str]:
    """Exact cash identities only; ambiguous symbols/keys are never guessed.

    Includes provider-labelled SME, trade-to-trade, trust and rights units in
    the stored cash universe. No debt, government securities or derivatives.
    Mapping does not assert liquidity, quote freshness or equity ownership.
    """
    candidates={};owners={}
    for r in records:
        symbol=str(r.get('trading_symbol') or '').strip().upper()
        key=str(r.get('instrument_key') or '')
        if r.get('segment')!='NSE_EQ' or r.get('instrument_type') not in CASH_SERIES or not symbol or not key.startswith('NSE_EQ|') or not key.split('|',1)[1]:continue
        if r.get('isin') and key.split('|',1)[1]!=r['isin']:continue
        candidates.setdefault(symbol,set()).add(key)
        owners.setdefault(key,set()).add(symbol)
    return {s:next(iter(keys)) for s,keys in candidates.items() if len(keys)==1 and len(owners[next(iter(keys))])==1}


def fetch_nse_cash_instruments() -> dict[str,str]:
    return cash_instrument_mapping(_download_nse_instrument_records())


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
    records = _download_nse_instrument_records()
    instruments = cash_instrument_mapping(records)
    if len(instruments)<1000:
        raise ValueError('Incomplete cash instrument master; existing mappings were preserved')

    with engine.connect() as con:
        symbols = [r[0] for r in con.execute(text("SELECT symbol FROM india.nse_symbols")).fetchall()]
        current = [r[0] for r in con.execute(text("SELECT symbol FROM india.prices WHERE date=(SELECT max(date) FROM india.prices)")).fetchall()]
    missing_reference=set(current)-set(symbols)
    symbols=sorted(set(symbols)|set(current))
    details={r.get('trading_symbol'):r for r in records if instruments.get(r.get('trading_symbol'))==r.get('instrument_key')}

    matched = {s: instruments[s] for s in symbols if s in instruments}
    unmatched = [s for s in symbols if s not in instruments]

    with engine.begin() as con:
        new_rows=[{'symbol':s,'key':instruments[s],'name':details[s].get('name'),'series':details[s].get('instrument_type')}
            for s in sorted(missing_reference) if s in instruments]
        if new_rows:
            con.execute(text('''INSERT INTO india.nse_symbols(symbol,name,series,upstox_instrument_key,fetched)
                VALUES(:symbol,:name,:series,:key,now()) ON CONFLICT(symbol) DO NOTHING'''),new_rows)
        con.execute(text("UPDATE india.nse_symbols SET upstox_instrument_key = :key WHERE symbol = :symbol"),
            [{'key':instruments.get(symbol),'symbol':symbol} for symbol in symbols])

    summary = {"total_symbols": len(symbols), "matched": len(matched), "unmatched": unmatched,'added_reference_rows':len(new_rows)}
    logger.info(
        "upstox instrument mapping: %d/%d symbols matched (%d unmatched)",
        len(matched), len(symbols), len(unmatched),
    )
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(map_instrument_keys())
