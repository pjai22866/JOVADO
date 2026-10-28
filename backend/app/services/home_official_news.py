"""Official macro headlines and BLS calendar, not a breaking-news wire."""
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse
from zoneinfo import ZoneInfo
import re
from html import unescape
import xml.etree.ElementTree as ET

import httpx

FEEDS = (
    ("RBI", "https://rbi.org.in/pressreleases_rss.xml"),
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("ECB", "https://www.ecb.europa.eu/rss/press.html"),
)
BLS_URL = "https://www.bls.gov/schedule/news_release/bls.ics"


def parse_headlines(content, source, now):
    root = ET.fromstring(content)
    result = []
    for item in root.findall(".//item"):
        title = unescape(re.sub(r"<[^>]+>", "", item.findtext("title") or "")).strip()
        link = (item.findtext("link") or "").strip()
        try:
            stamp = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (ValueError, TypeError):
            continue
        host = urlparse(link).hostname or ""
        if urlparse(link).scheme != "https" or not any(host == h or host.endswith('.'+h)
                for h in ("federalreserve.gov", "ecb.europa.eu", "rbi.org.in")):
            continue
        # RBI publishes local Indian release times without an RSS zone.
        # Expose this source-specific interpretation, never apply it to foreign feeds.
        inferred_zone = stamp.tzinfo is None and source == "RBI"
        if inferred_zone:
            stamp = stamp.replace(tzinfo=ZoneInfo("Asia/Kolkata"))
        if stamp.tzinfo is None or stamp > now or now-stamp > timedelta(days=14):
            continue
        if title:
            result.append({"title":title,"source":source,"url":link,"published_at":stamp.isoformat(),"time_basis":"RBI local release time interpreted as IST" if inferred_zone else "Source timezone"})
    return result


def parse_bls_calendar(content, now):
    # RFC5545 folding: continuation lines are part of the prior property.
    lines = re.sub(r"\r?\n[ \t]", "", content)
    events = []
    for block in lines.split("BEGIN:VEVENT")[1:]:
        fields = block.split("END:VEVENT", 1)[0].splitlines()
        title, start, uid = None, None, None
        for line in fields:
            if ":" not in line: continue
            key, value = line.split(":", 1)
            if key == "SUMMARY": title = value.replace("\\,", ",").replace("\\n", " ")
            if key == "UID": uid = value
            if key.startswith("DTSTART"):
                try:
                    if value.endswith("Z"):
                        start = datetime.strptime(value,"%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
                    elif "TZID=" in key:
                        tzname=key.split("TZID=",1)[1].split(";",1)[0].strip('"')
                        start=datetime.strptime(value,"%Y%m%dT%H%M%S").replace(tzinfo=ZoneInfo(tzname))
                    # Floating/date-only times stay unavailable, never guess IST.
                except (ValueError, KeyError):
                    start = None
        if title and start and now <= start <= now+timedelta(days=14):
            events.append({"id":uid or f"{title}:{start.isoformat()}","title":title,
                "starts_at":start.isoformat(),"source":"US BLS", "url":BLS_URL,
                "forecast":None,"actual":None,"scope":"Official schedule only; no consensus forecasts"})
    return sorted({e["id"]:e for e in events}.values(),key=lambda e:e["starts_at"])[:20]


def collect_official_news():
    now=datetime.now(timezone.utc)
    headlines, issues, statuses = [], [], []
    for source, url in FEEDS:
        try:
            response=httpx.get(url,timeout=10,follow_redirects=True)
            response.raise_for_status()
            rows=parse_headlines(response.text,source,now)
            headlines.extend(rows)
            statuses.append({"source":source,"status":"READY","count":len(rows)})
        except Exception as exc:
            statuses.append({"source":source,"status":"UNAVAILABLE"})
            issues.append(f"{source} feed unavailable ({type(exc).__name__})")
    try:
        response=httpx.get(BLS_URL,timeout=10,follow_redirects=True)
        response.raise_for_status()
        if 'BEGIN:VCALENDAR' not in response.text: raise ValueError('Not a calendar')
        events=parse_bls_calendar(response.text,now)
        statuses.append({"source":"BLS calendar","status":"READY","count":len(events)})
    except Exception as exc:
        events=[]
        statuses.append({"source":"BLS calendar","status":"UNAVAILABLE"})
        issues.append(f"BLS calendar unavailable ({type(exc).__name__})")
    from app.services.home_india_events import collect_india_events
    india=collect_india_events(now)
    issues.extend(india["issues"])
    statuses.extend(india["sources"])
    headlines=sorted({h["url"]:h for h in headlines}.values(),key=lambda h:h["published_at"],reverse=True)[:10]
    return {"india_events":india,"headlines":headlines,"events":events,"sources":statuses,"checked_at":now.isoformat(),"issues":issues,
        "scope":"Official RBI/Fed/ECB releases, NSE company events + BLS schedule; not complete international/geopolitical breaking news. Licensed news/calendar not connected."}
