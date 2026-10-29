"""Official, dated promoter ownership; never substitute Yahoo insider ownership."""
from datetime import UTC, datetime
from functools import lru_cache
from math import isfinite

import requests


def parse_shareholdings(payload: object, symbol: str) -> list[dict]:
    rows: dict[str, tuple[datetime, dict]] = {}
    if not isinstance(payload, list):
        return []
    for row in payload:
        if not isinstance(row, dict) or row.get("symbol") != symbol:
            continue
        try:
            period = datetime.strptime(row["date"], "%d-%b-%Y").date().isoformat()
            pct = float(row["pr_and_prgrp"])
            if not isfinite(pct) or not 0 <= pct <= 100:
                continue
        except (KeyError, ValueError, TypeError):
            continue
        item = {"date": period, "promoter_pct": pct, "filed_at": row.get("broadcastDate"), "record_id": str(row.get("recordId") or "")}
        # Filings can be revised. Select the most recently broadcast filing
        # for a reporting date, independent of provider list ordering.
        try:
            stamp = datetime.strptime(row.get("broadcastDate") or "", "%d-%b-%Y %H:%M:%S")
        except ValueError:
            continue
        previous = rows.get(period)
        if previous is None or stamp > previous[0]:
            rows[period] = (stamp, item)
    return [rows[key][1] for key in sorted(rows, reverse=True)][:8]


def get_company_disclosures(symbol: str) -> dict:
    return _cached_disclosures(symbol.upper(), int(datetime.now(tz=UTC).timestamp() // 900))


@lru_cache(maxsize=256)
def _cached_disclosures(symbol: str, bucket: int) -> dict:
    now = datetime.now(tz=UTC).isoformat()
    result = {"symbol": symbol, "source": "NSE shareholding filings", "retrieved_at": now, "status": "UNAVAILABLE", "history": [], "reason": None}
    try:
        with requests.Session() as session:
            session.headers.update({"User-Agent": "Mozilla/5.0", "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-shareholding-pattern"})
            response = session.get("https://www.nseindia.com/api/corporate-share-holdings-master", params={"index": "equities", "symbol": symbol}, timeout=8)
            response.raise_for_status()
            result["history"] = parse_shareholdings(response.json(), symbol)
        result["status"] = "READY" if result["history"] else "UNAVAILABLE"
        result["reason"] = None if result["history"] else "No matching, dated promoter disclosure returned by NSE."
    except (requests.RequestException, ValueError):
        result["reason"] = "NSE shareholding source is temporarily unavailable; promoter ownership is not estimated."
    return result
