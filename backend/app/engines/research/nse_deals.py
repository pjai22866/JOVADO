"""Official NSE bulk/block deal reader for sector drill-down.

This module reads only NSE's own large-deals endpoint.  It intentionally does
not infer buyer intent from price action: a reported deal is shown as an
official disclosure to review, never as a trade recommendation.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import text

from app.db.base import engine

logger = logging.getLogger(__name__)

_NSE_HOME = "https://www.nseindia.com"
_NSE_LARGE_DEALS = f"{_NSE_HOME}/api/snapshot-capital-market-largedeal"
_NSE_DEALS_REPORT = f"{_NSE_HOME}/report-detail/display-bulk-and-block-deals"
_CACHE: dict[str, Any] = {"data": None, "time": None}
_TTL_SECONDS = 15 * 60
_LOCK = threading.Lock()


def _lookup(row: dict[str, Any], *names: str) -> Any:
    normalised = {str(key).lower().replace("_", ""): value for key, value in row.items()}
    for name in names:
        value = normalised.get(name.lower().replace("_", ""))
        if value not in (None, ""):
            return value
    return None


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _flatten_records(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        # The endpoint may return named groups such as BULK_DEALS or a direct
        # record list depending on NSE's current site release.
        if any(key.lower() in {"symbol", "symbolname", "securityname"} for key in value):
            return [value]
        records: list[dict[str, Any]] = []
        for item in value.values():
            records.extend(_flatten_records(item))
        return records
    if isinstance(value, list):
        records: list[dict[str, Any]] = []
        for item in value:
            records.extend(_flatten_records(item))
        return records
    return []


def _normalise_deal(row: dict[str, Any]) -> dict[str, Any] | None:
    symbol = _lookup(row, "symbol", "symbolName", "securitySymbol")
    if not symbol:
        return None
    buy_qty = _number(_lookup(row, "buyQty", "buyQuantity", "buy_quantity"))
    sell_qty = _number(_lookup(row, "sellQty", "sellQuantity", "sell_quantity"))
    side_value = str(_lookup(row, "side", "buySell", "buySellIndicator", "action") or "").upper()
    if not side_value:
        if (buy_qty or 0) > 0 and (sell_qty or 0) <= 0:
            side_value = "BUY"
        elif (sell_qty or 0) > 0 and (buy_qty or 0) <= 0:
            side_value = "SELL"
        else:
            side_value = "REPORTED"
    return {
        "symbol": str(symbol).upper().strip(),
        "trade_date": _lookup(row, "date", "tradeDate", "timestamp"),
        "deal_type": _lookup(row, "dealType", "type", "category", "status") or "Reported deal",
        "side": side_value,
        "client_name": _lookup(row, "clientName", "client", "partyName", "buyerName", "sellerName"),
        "quantity": buy_qty if side_value == "BUY" else sell_qty if side_value == "SELL" else max(buy_qty or 0, sell_qty or 0) or None,
        "price": _number(_lookup(row, "price", "tradePrice", "buyPrice", "sellPrice", "wap")),
    }


def get_official_nse_deals() -> dict[str, Any]:
    """Read the latest official NSE large-deal report with a short TTL."""
    now = time.time()
    if _CACHE["data"] is not None and now - _CACHE["time"] < _TTL_SECONDS:
        return _CACHE["data"]

    with _LOCK:
        now = time.time()
        if _CACHE["data"] is not None and now - _CACHE["time"] < _TTL_SECONDS:
            return _CACHE["data"]
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36",
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "en-IN,en;q=0.9",
                "Referer": _NSE_DEALS_REPORT,
            }
            with httpx.Client(headers=headers, timeout=15, follow_redirects=True) as client:
                # NSE commonly requires an initial first-party page visit to
                # establish cookies before its public data endpoint responds.
                client.get(_NSE_HOME)
                response = client.get(_NSE_LARGE_DEALS)
                response.raise_for_status()
            payload = response.json()
            records = [_normalise_deal(row) for row in _flatten_records(payload)]
            data = {
                "source_status": "available",
                "source_url": _NSE_DEALS_REPORT,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "deals": [record for record in records if record is not None],
            }
        except Exception as exc:  # official source outages must not break indices
            logger.warning("Official NSE large-deal source unavailable: %s", exc)
            data = {
                "source_status": "unavailable",
                "source_url": _NSE_DEALS_REPORT,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "deals": [],
            }
        _CACHE["data"] = data
        _CACHE["time"] = now
        return data


def get_index_official_deals(index_name: str) -> dict[str, Any]:
    """Filter official disclosures to the selected index's constituents."""
    with engine.connect() as con:
        exists = con.execute(text("SELECT 1 FROM india.indices WHERE index_name=:name"), {"name": index_name}).first()
        if exists is None:
            return {"error": f"Unknown index: {index_name}"}
        rows = con.execute(
            text("""
                SELECT constituents.symbol, sectors.sector
                FROM india.index_constituents AS constituents
                LEFT JOIN india.sectors AS sectors ON sectors.symbol = constituents.symbol
                WHERE constituents.index_name=:name
            """),
            {"name": index_name},
        ).fetchall()
    sectors_by_symbol = {symbol: sector for symbol, sector in rows}
    source = get_official_nse_deals()
    deals = [
        {**deal, "sector": sectors_by_symbol[deal["symbol"]]}
        for deal in source["deals"]
        if deal["symbol"] in sectors_by_symbol
    ]
    return {
        "index_name": index_name,
        "source_status": source["source_status"],
        "source_url": source["source_url"],
        "fetched_at": source["fetched_at"],
        "deals": deals[:25],
    }
