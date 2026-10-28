"""Official NSE scheduled company events. Date-only notices never invent a release time."""
from datetime import datetime, timedelta
from urllib.parse import urlparse
import httpx
from app.services.market_data_freshness import INDIA_TIME

SOURCES=(('NSE meetings','https://www.nseindia.com/api/event-calendar?index=equities','meeting'),
         ('NSE corporate actions','https://www.nseindia.com/api/corporates-corporateActions?index=equities','action'),
         ('NSE announcements','https://www.nseindia.com/api/corporate-announcements?index=equities','announcement'))


def parse_events(rows,kind,now):
    if not isinstance(rows,list): raise ValueError('Invalid NSE payload')
    today=now.astimezone(INDIA_TIME).date()
    result=[]
    for r in rows:
        try:
            raw=r.get('date') if kind=='meeting' else r.get('exDate') if kind=='action' else r.get('an_dt')
            dt=datetime.strptime(raw,'%d-%b-%Y %H:%M:%S' if kind=='announcement' else '%d-%b-%Y')
        except (ValueError,TypeError): continue
        if not today-(timedelta(days=1) if kind=='announcement' else timedelta(0))<=dt.date()<=today+timedelta(days=14): continue
        if kind=='announcement' and dt.replace(tzinfo=INDIA_TIME)>now: continue
        symbol=r.get('symbol')
        title=r.get('purpose') if kind=='meeting' else r.get('subject') if kind=='action' else r.get('desc')
        if not symbol or not title: continue
        link=r.get('attchmntFile') if kind=='announcement' else None
        host=urlparse(link or '').hostname or ''
        if not link or urlparse(link).scheme!='https' or not any(host==h or host.endswith('.'+h) for h in ('nseindia.com','nsearchives.nseindia.com')):
            link='https://www.nseindia.com/companies-listing/corporate-filings-'+('event-calendar' if kind=='meeting' else 'actions' if kind=='action' else 'announcements')
        result.append({'symbol':symbol,'title':title,'date':dt.date().isoformat(),'kind':kind,'source':'NSE','url':link,
            'published_at':dt.replace(tzinfo=INDIA_TIME).isoformat() if kind=='announcement' else None,
            'time_known':kind=='announcement'})
    return sorted(result,key=lambda r:(r['date'],r['symbol']))


def collect_india_events(now):
    rows,issues,statuses=[],[],[]
    with httpx.Client(timeout=10,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json'},follow_redirects=True) as client:
        for source,url,kind in SOURCES:
            try:
                response=client.get(url);response.raise_for_status()
                parsed=parse_events(response.json(),kind,now)
                rows.extend(parsed)
                statuses.append({'source':source,'status':'READY','count':len(parsed)})
            except Exception:
                statuses.append({'source':source,'status':'UNAVAILABLE'})
                issues.append(f'{source} feed unavailable; do not assume there are no events.')
    return {'rows':rows,'sources':statuses,'issues':issues,'checked_at':now.isoformat()}
