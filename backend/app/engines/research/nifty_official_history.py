"""Official Nifty Indices daily-close history with a small local cache.

The Sector Rotation page needs the same completed daily-close source for the
benchmark and every sector. Yahoo's sector coverage is uneven: several valid
Nifty sector indices return a single row or no rows at all. Nifty Indices
publishes the daily OHLC history powering its public Historical Data report,
so this module uses that official source first.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import date, timedelta
from typing import Any

import httpx
import pandas as pd
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.index_value_history import IndexValueHistory

logger = logging.getLogger(__name__)

_BASE_URL = "https://www.niftyindices.com"
_HISTORY_ENDPOINT = f"{_BASE_URL}/Backpage.aspx/getHistoricaldatatabletoString"
_CACHE_SECONDS = 6 * 60 * 60
_LOCKS_GUARD = threading.Lock()
_LOCKS: dict[str, threading.Lock] = {}
_CACHE: dict[str, dict[str, Any]] = {}

# JOVADO's short labels are deliberately friendly in the UI. The official
# Historical Data report uses these formal names instead.
_OFFICIAL_NAME: dict[str, str] = {
    "Nifty 50": "NIFTY 50",
    # Broad market
    "Next 50": "NIFTY NEXT 50",
    "Nifty 100": "NIFTY 100",
    "Nifty 200": "NIFTY 200",
    "Nifty 500": "NIFTY 500",
    "Total Market": "NIFTY TOTAL MARKET",
    "Midcap 50": "NIFTY MIDCAP 50",
    "Midcap 100": "NIFTY MIDCAP 100",
    "Midcap 150": "NIFTY MIDCAP 150",
    "Midcap Select": "NIFTY MIDCAP SELECT",
    "Smallcap 50": "NIFTY SMALLCAP 50",
    "Smallcap 100": "NIFTY SMALLCAP 100",
    "Smallcap 250": "NIFTY SMALLCAP 250",
    "Microcap 250": "NIFTY MICROCAP 250",
    "Midsmallcap 400": "NIFTY MIDSMALLCAP 400",
    # Main sectors
    "Auto": "NIFTY AUTO",
    "Bank": "NIFTY BANK",
    "Chemicals": "NIFTY CHEMICALS",
    "Consumer Durables": "NIFTY CONSUMER DURABLES",
    "Energy": "NIFTY ENERGY",
    "Financial Services": "NIFTY FINANCIAL SERVICES",
    "FMCG": "NIFTY FMCG",
    "Healthcare": "NIFTY HEALTHCARE",
    "Infrastructure": "NIFTY INFRASTRUCTURE",
    "IT": "NIFTY IT",
    "Media": "NIFTY MEDIA",
    "Metal": "NIFTY METAL",
    "Oil & Gas": "NIFTY OIL & GAS",
    "Pharma": "NIFTY PHARMA",
    "Private Bank": "NIFTY PRIVATE BANK",
    "PSU Bank": "NIFTY PSU BANK",
    "Realty": "NIFTY REALTY",
    # Themes
    "Mobility": "NIFTY MOBILITY",
    "Housing": "NIFTY HOUSING",
    "India Consumption": "NIFTY INDIA CONSUMPTION",
    "Rural": "NIFTY RURAL",
    "MNC": "NIFTY MNC",
    "India Defence": "NIFTY INDIA DEFENCE",
    "EV & New Age Auto": "NIFTY EV & NEW AGE AUTOMOTIVE",
    "Non-Cyclical Consumer": "NIFTY NON-CYCLICAL CONSUMER",
    "Commodities": "NIFTY COMMODITIES",
    "Services Sector": "NIFTY SERVICES SECTOR",
    "CPSE": "NIFTY CPSE",
    "PSE": "NIFTY PSE",
    "India Tourism": "NIFTY INDIA TOURISM",
    "Dividend Opportunities": "NIFTY DIVIDEND OPPORTUNITIES 50",
    "Alpha 50": "NIFTY ALPHA 50",
    "India Digital": "NIFTY INDIA DIGITAL",
    # Strategy indices
    "Nifty100 Equal Weight": "NIFTY100 EQUAL WEIGHT",
    "Nifty100 Low Volatility 30": "NIFTY100 LOW VOLATILITY 30",
    "Midsmallcap400 Momentum Quality 100": "NIFTY MIDSMALLCAP400 MOMENTUM QUALITY 100",
    "Nifty200 Momentum 30": "NIFTY200 MOMENTUM 30",
}


def official_name(index_name: str) -> str:
    """Return the official report name, retaining an already-formal name."""
    return _OFFICIAL_NAME.get(index_name, index_name.upper())


def _source_lock(index_name: str) -> threading.Lock:
    """Coalesce duplicate requests for one index without serialising sectors."""
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(index_name, threading.Lock())


def _parse_rows(payload: dict[str, Any]) -> list[tuple[date, float]]:
    """Decode Nifty Indices' documented double-encoded response safely."""
    inner = payload.get("d", "[]")
    if isinstance(inner, str):
        if inner.strip().lower() in {"", "[]", "false", "null"}:
            return []
        try:
            inner = json.loads(inner)
        except json.JSONDecodeError:
            return []
    if not isinstance(inner, list):
        return []
    rows: list[tuple[date, float]] = []
    for item in inner:
        if not isinstance(item, dict):
            continue
        try:
            item_date = pd.to_datetime(item.get("HistoricalDate"), format="%d %b %Y").date()
            close = float(str(item.get("CLOSE", "")).replace(",", ""))
        except (TypeError, ValueError):
            continue
        rows.append((item_date, close))
    return sorted(set(rows), key=lambda row: row[0])


def _fetch_report(index_name: str, calendar_days: int) -> list[tuple[date, float]]:
    end = date.today()
    # The report limits one request to 365 days. 360 leaves room for a date
    # boundary while covering JOVADO's maximum 120 completed sessions.
    start = end - timedelta(days=min(max(calendar_days, 30), 360))
    name = official_name(index_name)
    cinfo = {
        "name": name,
        "startDate": start.strftime("%d %b %Y"),
        "endDate": end.strftime("%d %b %Y"),
        "indexName": name,
    }
    headers = {
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Content-Type": "application/json; charset=utf-8",
        "Origin": _BASE_URL,
        "Referer": f"{_BASE_URL}/reports/historical-data",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    }
    response = httpx.post(
        _HISTORY_ENDPOINT,
        json={"cinfo": str(cinfo).replace('"', "'")},
        headers=headers,
        timeout=30,
        follow_redirects=True,
    )
    response.raise_for_status()
    return _parse_rows(response.json())


def _store(index_name: str, rows: list[tuple[date, float]]) -> None:
    if not rows:
        return
    with engine.begin() as connection:
        for item_date, value in rows:
            stmt = pg_insert(IndexValueHistory).values(index_name=index_name, date=item_date, value=value)
            connection.execute(
                stmt.on_conflict_do_update(
                    index_elements=["index_name", "date"],
                    set_={"value": stmt.excluded.value},
                )
            )


def get_official_close_history(index_name: str, required_days: int) -> pd.Series:
    """Download/cache official closes and return exactly the requested tail.

    An empty series is an honest failure signal. No return is manufactured
    from another index or from a live quote.
    """
    if required_days < 1:
        return pd.Series(dtype=float)
    now = time.time()
    cached = _CACHE.get(index_name)
    if cached and now - cached["time"] < _CACHE_SECONDS:
        return cached["series"].tail(required_days + 1)
    with _source_lock(index_name):
        cached = _CACHE.get(index_name)
        if cached and time.time() - cached["time"] < _CACHE_SECONDS:
            return cached["series"].tail(required_days + 1)
        try:
            rows = _fetch_report(index_name, max(360, required_days * 3))
            if len(rows) < required_days + 1:
                return pd.Series(dtype=float)
            _store(index_name, rows)
            series = pd.Series(
                [value for _, value in rows],
                index=pd.to_datetime([item_date for item_date, _ in rows]),
                dtype=float,
            ).sort_index()
            _CACHE[index_name] = {"time": time.time(), "series": series}
            return series.tail(required_days + 1)
        except Exception:
            logger.exception("Official Nifty history unavailable for %s", index_name)
            return pd.Series(dtype=float)
