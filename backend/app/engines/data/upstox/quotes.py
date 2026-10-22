"""Thin wrapper over Upstox V2's live market-quote endpoint -- distinct
from candles.py, which only covers historical/intraday candles. This is
new integration surface: nothing in this codebase used a live quote
before get_live_index_values() (app/engines/research/all_index.py)
needed one.

Verified live against a real request/response before writing this (the
master prompt forbids assuming API shape) -- confirmed working for
NSE_INDEX instruments including three tickers that are permanently
404 on yfinance (Healthcare, Oil & Gas, Midsmallcap400 MQ100), and
cross-checked Nifty 50's numbers against yfinance's own values for the
same day: exact match.

    GET https://api.upstox.com/v2/market-quote/quotes?instrument_key=NSE_INDEX|Nifty 50,...
    Authorization: Bearer {access_token}

    {"status": "success", "data": {
        "NSE_INDEX:Nifty 50": {
            "last_price": 24231.85,
            "net_change": 153.55,   -- today's move vs prior close, in points
            "ohlc": {"open": ..., "high": ..., "low": ..., "close": 24231.85},
            ...
        }, ...
    }}

Response keys use the instrument_key with "|" replaced by ":" -- not the
same string you requested with, so callers must re-key by their own
requested instrument_key list, not by dict order.

v2 was used deliberately: v3 returned a 404 for this same endpoint when
tested live (v3 doesn't cover market-quote/quotes at time of writing).
"""
from __future__ import annotations

import httpx
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.engines.data.upstox.auth import get_active_token
from app.engines.data.upstox.candles import NotConnectedError

QUOTES_URL = "https://api.upstox.com/v2/market-quote/quotes"


def quote_timestamp(value) -> datetime | None:
    """Provider time, never substituted with the time we downloaded a quote."""
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            number = float(value)
            return datetime.fromtimestamp(number / 1000 if number > 1e11 else number, timezone.utc)
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def fetch_quotes(db: Session, instrument_keys: list[str]) -> dict[str, dict]:
    """instrument_key -> {"last_price": float, "net_change": float,
    "prev_close": float} for every key Upstox actually returned data
    for. Missing keys (e.g. a bad/delisted instrument_key) are simply
    absent from the result -- callers should treat those as "not
    covered" and fall through to their own fallback, not as an error."""
    if not instrument_keys:
        return {}

    token = get_active_token(db)
    if token is None:
        raise NotConnectedError(
            "Upstox not connected -- log in via the header badge (or GET /api/upstox/login) first"
        )
    headers = {"Authorization": f"Bearer {token.access_token}", "Accept": "application/json"}

    response = httpx.get(
        QUOTES_URL, headers=headers, params={"instrument_key": ",".join(instrument_keys)}, timeout=15.0
    )
    response.raise_for_status()
    raw = response.json()["data"]

    # Re-key by the exact instrument_key we requested with -- the response
    # uses "NSE_INDEX:Nifty 50" (colon), not "NSE_INDEX|Nifty 50" (pipe).
    # Equity response keys are trading symbols (NSE_EQ:INFY), whereas the
    # request uses ISIN keys. The provider's instrument_token is authoritative.
    # Index responses can also be matched by their exact colon-form key.
    by_instrument_key = {}
    duplicate_keys = set()
    for response_key, record in raw.items():
        exact_key = record.get("instrument_token") or response_key.replace(":", "|", 1)
        if exact_key in by_instrument_key:
            duplicate_keys.add(exact_key)
        by_instrument_key[exact_key] = record

    result: dict[str, dict] = {}
    for key in instrument_keys:
        rec = None if key in duplicate_keys else by_instrument_key.get(key)
        if rec is None:
            continue
        last_price = rec.get("last_price")
        net_change = rec.get("net_change")
        if last_price is None or net_change is None:
            continue
        fetched = datetime.now(timezone.utc)
        quoted = quote_timestamp(rec.get("timestamp"))
        result[key] = {
            "last_price": float(last_price),
            "net_change": float(net_change),
            "prev_close": float(last_price) - float(net_change),
            "quote_time": quoted.isoformat() if quoted else None,
            "fetched_at": fetched.isoformat(),
            "fresh": quoted is not None and -5 <= (fetched - quoted).total_seconds() <= 120,
        }
    return result
