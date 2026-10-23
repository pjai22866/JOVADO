"""Private watchlist filings: verified URLs, bounded acquisition, no news guesses."""
from datetime import datetime
from types import SimpleNamespace
from sqlalchemy import text

from app.domains.research_v2.contracts import DataStatus
from app.integrations.market_data.research_v2_context import acquire_official_events
from app.services.market_data_freshness import INDIA_TIME
from app.services.telegram_alerts import _deliver_event, get_or_create_market_pulse_policy
from app.services.telegram_intraday_monitor import load_state, save_state


def official_watchlist_events(db, token, now=None):
    now=now or datetime.now(INDIA_TIME)
    base=get_or_create_market_pulse_policy(db)
    if not token or not base.enabled or not base.personal_enabled: return {'status':'DISABLED'}
    policy=SimpleNamespace(personal_enabled=True,group_enabled=False)
    state=load_state(db,'official-filing-alerts')
    if not state:
        save_state(db,'official-filing-alerts',{'started_at':now.isoformat()})
        return {'status':'BASELINE_ONLY','reason':'No historical filing backlog will be broadcast.'}
    started=datetime.fromisoformat(state['started_at'])
    day=str(now.astimezone(INDIA_TIME).date())
    if state.get('day')!=day: state.update(day=day,completed=[],attempts={})
    rows=db.execute(text('''SELECT w.symbol,n.upstox_instrument_key FROM india.manual_watchlist_items w
        LEFT JOIN india.nse_symbols n USING(symbol) ORDER BY w.symbol''')).mappings().all()
    completed=set(state['completed']); attempts=state['attempts']; results=[]
    pending=[r for r in rows if r['symbol'] not in completed and now.timestamp()-attempts.get(r['symbol'],0)>=900]
    for row in pending[:5]:
        symbol=row['symbol']; attempts[symbol]=now.timestamp()
        if not row['upstox_instrument_key']: continue
        query=SimpleNamespace(as_of=now,instrument=SimpleNamespace(instrument_id=row['upstox_instrument_key'],trading_symbol=symbol))
        series=acquire_official_events(query)
        if series.status!=DataStatus.READY: continue
        successful=True
        for event in series.events:
            filing=event.filing
            if not started<filing.announcement_at<=now: continue
            message=f"📄 JOVADO • {symbol} OFFICIAL FILING\nAnnounced: {filing.announcement_at.astimezone(INDIA_TIME):%d-%m-%Y %H:%M} IST\nChecked: {now.astimezone(INDIA_TIME):%d-%m-%Y %H:%M} IST\n\n{filing.title[:700]}\n{filing.source_url}\n\nVerified NSE announcement, not a price forecast. Ex-date, event terms and sentiment are not inferred from the headline."
            result=_deliver_event(db,token,policy,event_key='official-filing:'+filing.filing_id,category='WATCHLIST_OFFICIAL_FILING',message=message)
            successful=successful and not result['failed'] and bool(result['sent']+result['skipped'])
            results.append(result)
        if successful: completed.add(symbol)
    state.update(completed=sorted(completed),attempts=attempts,coverage={'completed':len(completed),'total':len(rows)},checked_at=now.isoformat())
    save_state(db,'official-filing-alerts',state)
    return {'status':'READY','coverage':state['coverage'],'events':results}
