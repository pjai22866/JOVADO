"""Thin wrapper over Upstox V3's historical-candle endpoint.

Verified live against a real request/response example before writing this
(the master prompt forbids assuming API shape):

    GET https://api.upstox.com/v3/historical-candle/{instrument_key}/{unit}/{interval}/{to_date}/{from_date}
    Authorization: Bearer {access_token}

    {"status": "success", "data": {"candles": [
        ["2025-01-01T00:00:00+05:30", 53.1, 53.95, 51.6, 52.05, 235519861, 0],
        ...
    ]}}

Candle array order is fixed: timestamp (ISO8601, IST offset already
applied), open, high, low, close, volume, open_interest (equities: always
0, ignored here). instrument_key must be percent-encoded (it contains a
literal "|").

Per-request range limits (unit=minutes, interval<=15: 1 month; unit=hours:
1 quarter) are enforced by the caller (app/engines/data/jobs/
upstox_backfill.py), not here -- this function makes exactly one request
for whatever range it's given.
"""
from __future__ import annotations

from datetime import date, datetime
from urllib.parse import quote

import httpx
from sqlalchemy.orm import Session

from app.engines.data.upstox.auth import get_active_token

HISTORICAL_CANDLE_URL = (
    "https://api.upstox.com/v3/historical-candle/{instrument_key}/{unit}/{interval}/{to_date}/{from_date}"
)

# Separate endpoint for the CURRENT trading day specifically -- verified live
# against Upstox's docs before adding this (no date params; always "today"):
#   GET https://api.upstox.com/v3/historical-candle/intraday/{instrument_key}/{unit}/{interval}
# The regular historical-candle endpoint above is documented for completed
# sessions; whether it also covers today post-close isn't documented, so
# same-day analysis (e.g. comparing our footprint against a live broker
# chart for today) goes through this endpoint instead of guessing.
INTRADAY_CANDLE_URL = (
    "https://api.upstox.com/v3/historical-candle/intraday/{instrument_key}/{unit}/{interval}"
)


class NotConnectedError(RuntimeError):
    """No active Upstox token -- user needs to log in (header badge / GET /api/upstox/login)."""


def _parse_candles(response: httpx.Response) -> list[dict]:
    response.raise_for_status()
    candles = response.json()["data"]["candles"]
    return [
        {
            "ts": datetime.fromisoformat(c[0]),
            "open": c[1],
            "high": c[2],
            "low": c[3],
            "close": c[4],
            "volume": c[5],
        }
        for c in candles
    ]


def _auth_headers(db: Session) -> dict:
    token = get_active_token(db)
    if token is None:
        raise NotConnectedError(
            "Upstox not connected -- log in via the header badge (or GET /api/upstox/login) first"
        )
    return {"Authorization": f"Bearer {token.access_token}", "Accept": "application/json"}


def fetch_historical_candles(
    db: Session, instrument_key: str, unit: str, interval: str, from_date: date, to_date: date
) -> list[dict]:
    url = HISTORICAL_CANDLE_URL.format(
        instrument_key=quote(instrument_key, safe=""),
        unit=unit,
        interval=interval,
        to_date=to_date.isoformat(),
        from_date=from_date.isoformat(),
    )
    response = httpx.get(url, headers=_auth_headers(db), timeout=30.0)
    return _parse_candles(response)


def fetch_intraday_candles(db: Session, instrument_key: str, unit: str, interval: str) -> list[dict]:
    """Current trading day only, no date params. Use this for same-day
    analysis; use fetch_historical_candles for anything already closed."""
    url = INTRADAY_CANDLE_URL.format(
        instrument_key=quote(instrument_key, safe=""), unit=unit, interval=interval
    )
    response = httpx.get(url, headers=_auth_headers(db), timeout=30.0)
    return _parse_candles(response)
