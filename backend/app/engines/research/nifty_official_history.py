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
import math
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx
import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.index_value_history import IndexValueHistory

logger = logging.getLogger(__name__)

_BASE_URL = "https://www.niftyindices.com"
# This route is the one used by Nifty Indices' own Historical Data page.  It
# returns a JSON array despite its legacy ``text/html`` response header.
_HISTORY_ENDPOINT = f"{_BASE_URL}/BackPage/getHistoricaldatatabletoString"
_CACHE_SECONDS = 6 * 60 * 60
# The official report is capped at roughly one calendar year per request.
# Backfill is intentionally bounded: GCD needs dependable benchmark context,
# not a duplicate multi-decade market-data warehouse.
_MAX_BACKFILL_REPORTS = 4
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
    "Nifty Dividend Opportunities": "NIFTY DIVIDEND OPPORTUNITIES 50",
    "Alpha 50": "NIFTY ALPHA 50",
    "India Digital": "NIFTY INDIA DIGITAL",
    # Strategy indices
    "Nifty100 Equal Weight": "NIFTY100 EQUAL WEIGHT",
    "Nifty100 Low Volatility 30": "NIFTY100 LOW VOLATILITY 30",
    "Midsmallcap400 Momentum Quality 100": "NIFTY MIDSMALLCAP400 MOMENTUM QUALITY 100",
    "Nifty200 Momentum 30": "NIFTY200 MOMENTUM 30",
    "Nifty EV & New Age Auto": "NIFTY EV & NEW AGE AUTOMOTIVE",
}


def official_name(index_name: str) -> str:
    """Return the official report name, retaining an already-formal name."""
    return _OFFICIAL_NAME.get(index_name, index_name.upper())


def _source_lock(index_name: str) -> threading.Lock:
    """Coalesce duplicate requests for one index without serialising sectors."""
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(index_name, threading.Lock())


def _parse_rows(payload: Any) -> list[tuple[date, float]]:
    """Decode either current or legacy official report response safely."""
    inner = payload.get("d", "[]") if isinstance(payload, dict) else payload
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


def _fetch_report(index_name: str, calendar_days: int, *, end_date: date | None = None) -> list[tuple[date, float]]:
    """Fetch one official report window, warming the public-site session first.

    Nifty Indices sometimes returns an HTML challenge page to a bare POST even
    though the report is publicly available.  Visiting the official report
    page first gives the request the same cookies as a normal browser.  A
    failed warm-up is deliberately non-fatal because the direct JSON endpoint
    can still succeed on quieter runs.
    """
    end = end_date or date.today()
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
        "X-Requested-With": "XMLHttpRequest",
    }
    with httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": headers["User-Agent"]}) as client:
        try:
            client.get(f"{_BASE_URL}/reports/historical-data")
        except httpx.HTTPError:
            logger.debug("Official Nifty report-page warm-up failed for %s", index_name, exc_info=True)
        response = client.post(
            _HISTORY_ENDPOINT,
            json={"cinfo": str(cinfo).replace('"', "'")},
            headers=headers,
        )
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as exc:
        content_type = response.headers.get("content-type", "unknown")
        raise RuntimeError(f"official report returned non-JSON content ({content_type})") from exc
    return _parse_rows(payload)


def _store(index_name: str, rows: list[tuple[date, float]]) -> None:
    if not rows:
        return
    from app.services.index_data_integrity import valid_completed_date
    with engine.begin() as connection:
        for item_date, value in rows:
            if not valid_completed_date(item_date) or not math.isfinite(value) or value <= 0:
                continue
            stmt = pg_insert(IndexValueHistory).values(index_name=index_name, date=item_date, value=value, source='NIFTY_INDICES_OFFICIAL', verified_at=datetime.now(timezone.utc))
            connection.execute(
                stmt.on_conflict_do_update(
                    index_elements=["index_name", "date"],
                    set_={"value": stmt.excluded.value, "source": stmt.excluded.source, "verified_at": stmt.excluded.verified_at},
                )
            )


def _stored_series(index_name: str) -> pd.Series:
    """Read the sole local official-index master for one benchmark."""
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT date, value FROM india.index_value_history WHERE index_name=:index_name AND source='NIFTY_INDICES_OFFICIAL' ORDER BY date"),
            {"index_name": index_name},
        ).fetchall()
    if not rows:
        return pd.Series(dtype=float)
    return pd.Series(
        [float(row.value) for row in rows],
        index=pd.to_datetime([row.date for row in rows]),
        dtype=float,
    ).sort_index()


def get_official_close_history(index_name: str, required_days: int, *, force_refresh: bool = False) -> pd.Series:
    """Refresh/cache official closes and return the local requested tail.

    The function never manufactures a benchmark from another index or a live
    quote.  When the official source is temporarily delayed, already verified
    local closes remain readable so callers can state the exact ``data as of``
    date instead of incorrectly reporting that all history disappeared.
    ``force_refresh`` is used by the once-daily verified pipeline; web pages
    do not call this function.
    """
    if required_days < 1:
        return pd.Series(dtype=float)
    now = time.time()
    cached = _CACHE.get(index_name)
    if cached and not force_refresh and now - cached["time"] < _CACHE_SECONDS:
        return cached["series"].tail(required_days + 1)
    with _source_lock(index_name):
        cached = _CACHE.get(index_name)
        if cached and not force_refresh and time.time() - cached["time"] < _CACHE_SECONDS:
            return cached["series"].tail(required_days + 1)
        series = _stored_series(index_name)
        try:
            # Refresh the newest official report every scheduled run. If a
            # newly seeded index is still shallow, walk backwards in bounded
            # report windows and merge into this same master table. No proxy
            # series or duplicate index storage is created.
            rows = _fetch_report(index_name, 360)
            _store(index_name, rows)
            series = _stored_series(index_name)
            reports = 0
            while len(series) < required_days + 1 and not series.empty and reports < _MAX_BACKFILL_REPORTS:
                earliest = series.index[0].date()
                older_rows = _fetch_report(index_name, 360, end_date=earliest - timedelta(days=1))
                if not older_rows:
                    break
                _store(index_name, older_rows)
                series = _stored_series(index_name)
                reports += 1
                if series.index[0].date() >= earliest:
                    break
            _CACHE[index_name] = {"time": time.time(), "series": series}
            return series.tail(required_days + 1)
        except Exception as exc:
            logger.warning(
                "Official Nifty history refresh unavailable for %s; retaining %s local completed closes (%s)",
                index_name,
                len(series),
                type(exc).__name__,
            )
            # Persisted official history remains useful but must be labelled
            # stale by the scheduled job if its final session differs from
            # the verified cash session.
            _CACHE[index_name] = {"time": time.time(), "series": series}
            return series.tail(required_days + 1)
