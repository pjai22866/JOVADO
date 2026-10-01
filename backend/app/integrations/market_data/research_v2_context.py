"""Official raw context only. Missing providers are explicit, never neutral signals."""
from datetime import datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from zoneinfo import ZoneInfo

import httpx

from app.domains.research_v2.contracts import DataStatus
from app.domains.research_v2.corporate_events import (
    CorporateEventSeries, CorporateEventObservation, CorporateEventKind,
    CorporateEventState, OfficialFilingReference, OfficialEventSource,
)


@lru_cache(maxsize=256)
def _announcements(symbol: str, date_text: str, bucket: int):
    day = datetime.fromisoformat(date_text)
    with httpx.Client(timeout=8.0, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.nseindia.com/"}) as client:
        client.get("https://www.nseindia.com/")
        result = client.get("https://www.nseindia.com/api/corporate-announcements", params={
            "index": "equities", "symbol": symbol,
            "from_date": (day - timedelta(days=30)).strftime("%d-%m-%Y"),
            "to_date": day.strftime("%d-%m-%Y"),
        })
        result.raise_for_status()
        rows = result.json()
        if not isinstance(rows, list):
            raise ValueError("Unexpected NSE response")
        return rows


def acquire_official_events(snapshot):
    as_of = snapshot.as_of
    base = dict(instrument_id=snapshot.instrument.instrument_id, retrieved_at=as_of)
    try:
        rows = _announcements(snapshot.instrument.trading_symbol, as_of.date().isoformat(), int(as_of.timestamp() // 900))
        events = {}
        rejected = 0
        for row in rows:
            # Never attribute another company's filing to the selected symbol.
            if str(row.get("symbol", "")).upper() != snapshot.instrument.trading_symbol:
                rejected += 1
                continue
            try:
                announced = datetime.strptime(row["an_dt"], "%d-%b-%Y %H:%M:%S").replace(tzinfo=ZoneInfo("Asia/Kolkata"))
                if announced > as_of:
                    continue
                url = row["attchmntFile"]
                title = str(row.get("attchmntText") or row.get("desc") or "NSE filing")[:1000]
                event_id = sha256(f"{snapshot.instrument.trading_symbol}:{url}:{announced}".encode()).hexdigest()
                filing = OfficialFilingReference(source=OfficialEventSource.NSE, filing_id=event_id,
                    source_url=url, title=title, announcement_at=announced, captured_at=as_of)
                # Do not infer ex dates, ratios or event terms from prose headlines.
                events[event_id] = CorporateEventObservation(event_id=event_id,
                    kind=CorporateEventKind.OTHER_MATERIAL_DISCLOSURE,
                    state=CorporateEventState.ANNOUNCED, filing=filing,
                    notes=("Official announcement; structured action terms not supplied.",))
            except (KeyError, ValueError, TypeError):
                rejected += 1
        return CorporateEventSeries(**base, status=DataStatus.READY if not rejected else DataStatus.UNAVAILABLE,
            events=tuple(sorted(events.values(), key=lambda e: (e.filing.announcement_at, e.event_id))),
            reason=f"{rejected} official records could not be validated; coverage incomplete." if rejected else None,
            quality_flags=("nse_announcements_last_30_days_only", "structured_action_terms_unavailable"))
    except Exception as exc:
        return CorporateEventSeries(**base, status=DataStatus.UNAVAILABLE,
            reason=f"Official NSE announcements unavailable ({type(exc).__name__}).")
