"""Bounded round-robin research refresh; never a whole-market polling loop."""
from sqlalchemy import text
from datetime import datetime
from app.db.base import SessionLocal
from app.services.telegram_intraday_monitor import load_state,save_state


def refresh_watchlist_batch(db, now):
    symbols=db.execute(text('SELECT symbol FROM india.manual_watchlist_items ORDER BY symbol')).scalars().all()
    if not symbols: return {'status':'EMPTY'}
    state=load_state(db,'watchlist-monitor')
    if now.timestamp()-state.get('attempted_at',0)<300: return {'status':'NOT_DUE'}
    offset=int(state.get('offset',0))%len(symbols)
    batch=[symbols[(offset+i)%len(symbols)] for i in range(min(2,len(symbols)))]
    state.update(attempted_at=now.timestamp(),offset=(offset+len(batch))%len(symbols),total=len(symbols),batch=batch)
    save_state(db,'watchlist-monitor',state)
    from app.api.research_v2_live import SymbolResearchRequest, get_research_snapshot_service,get_supplemental_research_service,analyze_symbol_research
    from app.domains.research_v2.setup_monitor import build_monitor_observation
    from app.services.setup_monitor_store import record_observation
    from app.services.market_data_freshness import latest_completed_market_date, INDIA_TIME
    completed=[];failed=[]
    for symbol in batch:
        try:
            with SessionLocal() as session:
                result=analyze_symbol_research(SymbolResearchRequest(symbol=symbol,include_charts=False),
                    get_research_snapshot_service(session),get_supplemental_research_service(session))
                day=next((f for f in result.report.timeframe_coverage if f.timeframe.value=='D'),None)
                expected,_=latest_completed_market_date(now)
                if not day or day.status.value!='READY' or not day.confirmed_through or day.confirmed_through.astimezone(INDIA_TIME).date()!=expected:
                    failed.append(symbol);continue
                observation=build_monitor_observation(result.report,observed_at=datetime.now(INDIA_TIME))
                if observation.status.value=='UNAVAILABLE': failed.append(symbol);continue
                record_observation(session,observation)
                completed.append(symbol)
        except Exception:
            failed.append(symbol)  # Last successful provider/report evidence is not fabricated.
    state.update(checked_at=now.isoformat(),completed=completed,failed=failed)
    save_state(db,'watchlist-monitor',state)
    return {'status':'READY' if not failed else 'PARTIAL','batch':batch,'completed':completed,'failed':failed,'total':len(symbols)}
