"""Read dated public StockeZee result lists."""
import json
import re
from datetime import date
from pathlib import Path
from threading import Lock
from time import monotonic

import requests

_DELIVERY_CONDITIONS = {
    "stockezee_low_delivery": "low_delivery_percentage",
    "stockezee_quantity_spike": "delivery_quantity_spike_20d",
    "stockezee_delivery_above_20d": "delivery_percentage_above_20d_average",
}
_DELIVERY_URL = "https://webapi.stockezee.com/api/stock/technical-indicators/cross-filter"
_BREAKOUT_URL = "https://www.stockezee.com/stock-screener/technical/price-action/previous-day-high-breakout"
_CANDLESTICK_URL = "https://webapi.stockezee.com/api/nse-candle-sticks/per-day-patterns"
_AUDIT_SESSION = date(2026, 11, 11)
_AUDIT_SNAPSHOT = Path(__file__).with_name("stockezee_snapshot_2026_11_11.json")
_NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S)
_candlestick_lock = Lock()
_candlestick_cache = None
_candlestick_cache_until = 0.0


class StockeZeeError(ValueError):
    def __init__(self, message, *, status_code=502):
        super().__init__(message)
        self.status_code = status_code


def _candlestick_payload():
    global _candlestick_cache, _candlestick_cache_until
    with _candlestick_lock:
        if monotonic() < _candlestick_cache_until:
            return _candlestick_cache
        response = requests.get(
            _CANDLESTICK_URL, headers={"Origin": "https://www.stockezee.com"}, timeout=(3, 8),
        )
        response.raise_for_status()
        payload = response.json()
        if payload["status"] != 1 or not isinstance(payload["data"], dict):
            raise StockeZeeError("StockeZee’s daily candlestick list is unavailable.")
        _candlestick_cache = payload["data"]
        _candlestick_cache_until = monotonic() + 60
        return _candlestick_cache


def stockezee_candlestick_symbols(condition: str, session: date) -> set[str]:
    key = condition.replace("_", " ")
    try:
        rows = _candlestick_payload().get(key)
        if not isinstance(rows, list) or not rows:
            raise StockeZeeError("StockeZee has no dated list for this pattern.")
        dates = {date.fromisoformat(row["candle_date"][:10]) for row in rows}
        symbols = {row["symbol_name"].strip().upper() for row in rows}
        if "" in symbols or len(symbols) != len(rows):
            raise StockeZeeError("StockeZee’s candlestick list has missing or duplicate symbols.")
    except StockeZeeError:
        raise
    except (requests.RequestException, KeyError, TypeError, ValueError, AttributeError) as exc:
        raise StockeZeeError("StockeZee’s daily candlestick list could not be read.") from exc
    if dates != {session}:
        reported = ", ".join(str(day) for day in sorted(dates))
        raise StockeZeeError(f"StockeZee shows {reported}. TradON shows {session}.", status_code=409)
    return symbols


def _delivery_rows(condition):
    response = requests.post(
        _DELIVERY_URL,
        json={"Indicatorslabel": "DELIVERY", "condition": condition, "page": 1, "limit": 2000, "search": ""},
        headers={"Origin": "https://www.stockezee.com"},
        timeout=(3, 8),
    )
    response.raise_for_status()
    payload = response.json()
    if payload["status"] != 1:
        raise StockeZeeError("StockeZee did not return a successful Delivery result.")
    data = payload["data"]
    rows = data["results"][condition]
    if data["isNextPageAvailable"] or data["total"] != len(rows) or len(rows) >= 2000:
        raise StockeZeeError("StockeZee returned an incomplete Delivery result.")
    return rows


def _breakout_rows():
    response = requests.get(_BREAKOUT_URL, timeout=(3, 8))
    response.raise_for_status()
    match = _NEXT_DATA.search(response.text)
    if match is None:
        raise StockeZeeError("StockeZee’s public breakout list is unavailable.")
    return json.loads(match.group(1))["props"]["pageProps"]["initialData"]


def stockezee_symbols(condition: str, session: date) -> set[str]:
    delivery = _DELIVERY_CONDITIONS.get(condition)
    date_field = "signal_date" if delivery else "created_at"
    try:
        rows = _delivery_rows(delivery) if delivery else _breakout_rows()
        if not isinstance(rows, list) or not rows:
            raise StockeZeeError("StockeZee returned no dated rows to compare.")
        dates = {date.fromisoformat(row[date_field][:10]) for row in rows}
        symbols = {row["symbol_name"].strip().upper() for row in rows}
        if len(symbols) != len(rows) or "" in symbols:
            raise StockeZeeError("StockeZee’s result contains missing or duplicate stock symbols.")
    except StockeZeeError:
        raise
    except (requests.RequestException, KeyError, TypeError, ValueError, AttributeError) as exc:
        raise StockeZeeError("StockeZee’s public result could not be read.") from exc
    if dates != {session}:
        reported = ", ".join(str(day) for day in sorted(dates))
        raise StockeZeeError(
            f"StockeZee shows {reported}. TradON shows {session}. Comparison requires matching session dates.",
            status_code=409,
        )
    return symbols


def stockezee_reference_list(condition: str, session: date) -> tuple[set[str], str]:
    try:
        return stockezee_symbols(condition, session), "public"
    except StockeZeeError:
        if session != _AUDIT_SESSION:
            raise
        # Preserve the public 11 November lists captured during the parity audit
        # after the vendor rolls its current result forward to another session.
        snapshot = json.loads(_AUDIT_SNAPSHOT.read_text(encoding="utf-8"))
        if condition not in snapshot:
            raise
        return set(snapshot[condition]), "audit_snapshot"
