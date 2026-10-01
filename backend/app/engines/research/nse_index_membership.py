"""Official Nifty constituent audit and user-triggered local sync.

The local index table began as a compact seed list.  It is useful for an
initial dashboard, but it must not be presented as a complete official index
universe once NSE/Nifty Indices changes a composition.  This module reads the
official Nifty Indices constituent CSV for one index, clearly audits the
difference, and mutates the local list only after an explicit UI action.
"""
from __future__ import annotations

import csv
import io
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import text

from app.db.base import engine
from app.engines.research.nifty_official_history import official_name

logger = logging.getLogger(__name__)

_NIFTY_INDICES = "https://www.niftyindices.com"
_TTL_SECONDS = 6 * 60 * 60
_CACHE: dict[str, dict[str, Any]] = {}
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()

# The visible index name normally maps 1:1 to the official CSV filename.
# Oil & Gas is the one legacy naming variant seen in the Nifty portal, so
# try both official spellings rather than silently treating one as empty.
_CSV_SLUG_ALIASES: dict[str, tuple[str, ...]] = {
    "Oil & Gas": ("niftyoilgas", "niftyoilandgas"),
}


def _file_slug(index_name: str) -> str:
    """Nifty Indices uses `ind_niftyenergylist.csv` style filenames."""
    return "".join(char.lower() for char in official_name(index_name) if char.isalnum())


def _constituent_url(index_name: str) -> str:
    return f"{_NIFTY_INDICES}/IndexConstituent/ind_{_file_slug(index_name)}list.csv"


def _constituent_urls(index_name: str) -> list[str]:
    slugs = _CSV_SLUG_ALIASES.get(index_name, (_file_slug(index_name),))
    return [f"{_NIFTY_INDICES}/IndexConstituent/ind_{slug}list.csv" for slug in slugs]


def _source_lock(index_name: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(index_name, threading.Lock())


def _official_constituents(index_name: str) -> dict[str, Any]:
    cached = _CACHE.get(index_name)
    ttl = _TTL_SECONDS if cached and cached["data"].get("source_status") == "available" else 2 * 60
    if cached and time.time() - cached["time"] < ttl:
        return cached["data"]

    with _source_lock(index_name):
        cached = _CACHE.get(index_name)
        ttl = _TTL_SECONDS if cached and cached["data"].get("source_status") == "available" else 2 * 60
        if cached and time.time() - cached["time"] < ttl:
            return cached["data"]
        urls = _constituent_urls(index_name)
        url = urls[0]
        try:
            constituents: list[dict[str, Any]] = []
            last_error: Exception | None = None
            for candidate in urls:
                try:
                    response = httpx.get(
                        candidate,
                        headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"},
                        timeout=20,
                        follow_redirects=True,
                    )
                    response.raise_for_status()
                    rows = list(csv.DictReader(io.StringIO(response.text)))
                    constituents = [
                        {"symbol": str(row.get("Symbol") or "").strip().upper(), "company_name": str(row.get("Company Name") or "").strip() or None, "industry": str(row.get("Industry") or "").strip() or None}
                        for row in rows if str(row.get("Symbol") or "").strip()
                    ]
                    if constituents:
                        url = candidate
                        break
                except Exception as exc:
                    last_error = exc
            if not constituents:
                raise last_error or ValueError("Official CSV contained no constituent symbols")
            data = {
                "source_status": "available",
                "source_url": url,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "constituents": constituents,
            }
        except Exception as exc:
            logger.warning("Official index constituent source unavailable for %s: %s", index_name, exc)
            data = {
                "source_status": "unavailable",
                "source_url": url,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "constituents": [],
            }
        _CACHE[index_name] = {"data": data, "time": time.time()}
        return data


def get_index_membership_audit(index_name: str) -> dict[str, Any]:
    with engine.connect() as con:
        exists = con.execute(text("SELECT 1 FROM india.indices WHERE index_name=:name"), {"name": index_name}).first()
        if exists is None:
            return {"error": f"Unknown index: {index_name}"}
        local = [row[0] for row in con.execute(
            text("SELECT symbol FROM india.index_constituents WHERE index_name=:name ORDER BY symbol"),
            {"name": index_name},
        ).fetchall()]

    official = _official_constituents(index_name)
    official_symbols = {row["symbol"] for row in official["constituents"]}
    local_symbols = set(local)
    return {
        "index_name": index_name,
        "source_status": official["source_status"],
        "source_url": official["source_url"],
        "fetched_at": official["fetched_at"],
        "official_count": len(official_symbols) if official["source_status"] == "available" else None,
        "local_count": len(local_symbols),
        "coverage_count": len(local_symbols & official_symbols) if official["source_status"] == "available" else None,
        "missing_from_local": sorted(official_symbols - local_symbols),
        "local_not_in_official": sorted(local_symbols - official_symbols),
        "official_constituents": official["constituents"],
    }


def get_all_sector_membership_audits() -> dict[str, Any]:
    """Audit every JOVADO sector index against its own official CSV.

    This is intentionally read-only.  The UI presents every coverage gap and
    requires the user to synchronize each index explicitly.
    """
    with engine.connect() as con:
        names = [row[0] for row in con.execute(
            text("SELECT index_name FROM india.indices WHERE category='Sector' ORDER BY index_name")
        ).fetchall()]
    with ThreadPoolExecutor(max_workers=4) as pool:
        audits = list(pool.map(get_index_membership_audit, names))
    available = [audit for audit in audits if audit.get("source_status") == "available"]
    matched = [audit for audit in available if not audit["missing_from_local"] and not audit["local_not_in_official"]]
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "total_sectors": len(audits),
        "official_sources_available": len(available),
        "fully_matched": len(matched),
        "audits": audits,
    }


def get_all_index_membership_audits() -> dict[str, Any]:
    """Read-only official-universe audit for every real Nifty index.

    F&O Stocks is a JOVADO watch-universe, not an NSE Index; all other local
    categories must be checked so no broad, thematic or strategy constituent
    silently falls outside the official comparison universe.
    """
    with engine.connect() as con:
        names = [row[0] for row in con.execute(
            text("SELECT index_name FROM india.indices WHERE category <> 'F&O' ORDER BY category, index_name")
        ).fetchall()]
    with ThreadPoolExecutor(max_workers=4) as pool:
        audits = list(pool.map(get_index_membership_audit, names))
    available = [audit for audit in audits if audit.get("source_status") == "available"]
    matched = [audit for audit in available if not audit["missing_from_local"] and not audit["local_not_in_official"]]
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "total_indices": len(audits),
        "official_sources_available": len(available),
        "fully_matched": len(matched),
        "audits": audits,
    }


def sync_index_membership(index_name: str) -> dict[str, Any]:
    """Replace one local membership list with its official CSV after a user action."""
    source = _official_constituents(index_name)
    if source["source_status"] != "available":
        return {"error": "Official Nifty constituent source is currently unavailable; nothing was changed."}
    symbols = sorted({row["symbol"] for row in source["constituents"]})
    if not symbols:
        return {"error": "Official Nifty constituent source returned no symbols; nothing was changed."}

    with engine.begin() as con:
        exists = con.execute(text("SELECT 1 FROM india.indices WHERE index_name=:name"), {"name": index_name}).first()
        if exists is None:
            return {"error": f"Unknown index: {index_name}"}
        con.execute(text("DELETE FROM india.index_constituents WHERE index_name=:name"), {"name": index_name})
        con.execute(
            text("INSERT INTO india.index_constituents (index_name, symbol) VALUES (:index_name, :symbol)"),
            [{"index_name": index_name, "symbol": symbol} for symbol in symbols],
        )

    # Existing analysis caches may still have a snapshot from the old list.
    # The next read recomputes from the synchronized memberships; no price or
    # historical table is altered here.
    from app.engines.research import all_index

    all_index._STOCK_TABLE_CACHE.pop(index_name, None)
    all_index._SECTOR_ROTATION_CACHE["data"] = None
    _CACHE.pop(index_name, None)
    return {"synced": True, "index_name": index_name, "official_count": len(symbols)}
