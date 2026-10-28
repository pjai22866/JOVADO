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
FED_CALENDAR_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"


def parse_fed_meetings(content, now):
    """Published meeting date ranges only; never invent a release hour."""
    import calendar
    from datetime import date
    from bs4 import BeautifulSoup
    soup=BeautifulSoup(content,'html.parser')
    today=now.astimezone(ZoneInfo('America/New_York')).date()
    months={name.lower():i for i in range(1,13) for name in (calendar.month_name[i],calendar.month_abbr[i])}
    events=[]
    for panel in soup.select('.panel'):
        heading=panel.select_one('.panel-heading')
        year_match=re.search(r'\b(20\d{2}) FOMC Meetings\b',heading.get_text(' ',strip=True) if heading else '')
        if not year_match:continue
        year=int(year_match[1])
        for row in panel.select('.fomc-meeting, .fomc-meeting--shaded'):
            month=row.select_one('.fomc-meeting__month');days=row.select_one('.fomc-meeting__date')
            if not month or not days:continue
            names=month.get_text(strip=True).lower().split('/')
            numbers=re.fullmatch(r'(\d{1,2})(?:-(\d{1,2}))?\*?',days.get_text(strip=True))
            if not numbers or any(name not in months for name in names):continue
            try:
                start=date(year,months[names[0]],int(numbers[1]))
                end=date(year,months[names[-1]],int(numbers[2] or numbers[1]))
            except ValueError:continue
            if start>end or end<today or start>today+timedelta(days=14):continue
            events.append({'id':f'fomc:{start}','title':'FOMC meeting','starts_at':start.isoformat(),
                'ends_on':end.isoformat(),'time_precision':'DATE_ONLY','source':'Federal Reserve',
                'url':FED_CALENDAR_URL,'forecast':None,'actual':None,
                'scope':'Published US Eastern meeting dates; exact release time is not supplied here.'})
    return sorted({e['id']:e for e in events}.values(),key=lambda e:e['starts_at'])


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
    try:
        response=httpx.get(FED_CALENDAR_URL,timeout=10,follow_redirects=True)
        response.raise_for_status()
        if 'FOMC Meetings' not in response.text:raise ValueError('Meeting schedule missing')
        fed=parse_fed_meetings(response.text,now)
        events.extend(fed)
        statuses.append({'source':'Federal Reserve meeting calendar','status':'READY','count':len(fed)})
    except Exception as exc:
        statuses.append({'source':'Federal Reserve meeting calendar','status':'UNAVAILABLE'})
        issues.append(f'Fed meeting calendar unavailable ({type(exc).__name__})')
    from app.services.home_india_events import collect_india_events
    india=collect_india_events(now)
    issues.extend(india["issues"])
    statuses.extend(india["sources"])
    headlines=sorted({h["url"]:h for h in headlines}.values(),key=lambda h:h["published_at"],reverse=True)[:10]
    events=sorted(events,key=lambda e:e['starts_at'])[:24]
    return {"india_events":india,"headlines":headlines,"events":events,"sources":statuses,"checked_at":now.isoformat(),"issues":issues,
        "scope":"Official RBI/Fed/ECB releases, NSE company events, BLS schedule and Fed meeting dates; not complete international/geopolitical breaking news. Date-only events do not imply a release hour. Licensed news/calendar not connected."}
