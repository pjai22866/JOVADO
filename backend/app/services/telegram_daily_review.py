"""One compact completed-day review, using existing results, never new scans."""
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import text

from app.services.market_data_freshness import INDIA_TIME
from app.services.telegram_alerts import _deliver_event, get_or_create_market_pulse_policy
from app.services.telegram_intraday_monitor import load_state, save_state

SCANNERS = {'native_08_daily_breakout':'Daily Breakout','native_03_vcp_daily':'VCP (Daily)'}


def scanner_changes(db, as_of):
    sections=[]
    for scanner,label in SCANNERS.items():
        current=db.execute(text("SELECT run_id FROM india.scanner_runs WHERE scanner_id=:scanner AND as_of_date=:day AND run_kind='native_engine' AND status='COMPLETE'"),{'scanner':scanner,'day':as_of}).scalar()
        prior=db.execute(text("SELECT run_id,as_of_date FROM india.scanner_runs WHERE scanner_id=:scanner AND as_of_date<:day AND run_kind='native_engine' AND status='COMPLETE' ORDER BY as_of_date DESC LIMIT 1"),{'scanner':scanner,'day':as_of}).mappings().first()
        if not current:
            sections.append(f'{label}: completed scan unavailable.');continue
        if not prior:
            sections.append(f'{label}: current scan saved; previous completed run unavailable, so new matches cannot be verified.');continue
        rows=db.execute(text('''SELECT m.symbol,p.close FROM india.scanner_memberships m
            JOIN india.prices p ON p.symbol=m.symbol AND p.date=:day
            JOIN LATERAL (SELECT AVG(h.close*h.volume) turnover,COUNT(*) observations FROM
              (SELECT close,volume FROM india.prices WHERE symbol=m.symbol AND date<=:day ORDER BY date DESC LIMIT 20) h) liquid ON true
            WHERE m.run_id=:current AND NOT EXISTS(SELECT 1 FROM india.scanner_memberships old
              WHERE old.run_id=:prior AND old.symbol=m.symbol)
            AND p.close>=20 AND liquid.observations=20 AND liquid.turnover>=10000000
            ORDER BY liquid.turnover DESC,m.symbol'''),{'day':as_of,'current':current,'prior':prior['run_id']}).mappings().all()
        lines=[f"{label}: {len(rows)} liquid new matches vs {prior['as_of_date']:%d-%m-%Y}", 'Gate: price ≥₹20 and 20-session average turnover ≥₹1Cr.']
        from app.services.telegram_research_workflow import stock_snapshot
        for row in rows[:6]:
            lines.append(f"• {row['symbol']} · ₹{float(row['close']):,.2f}")
            snapshot=stock_snapshot(row['symbol'])
            delivery=snapshot.get('delivery') or {}
            if snapshot.get('as_of')==as_of.isoformat() and delivery.get('data_as_of')==as_of.isoformat():
                lines.append(f"  Delivery {delivery.get('baseline_trend','UNAVAILABLE')} · OBV {(delivery.get('obv') or {}).get('trend','UNAVAILABLE')}")
            else: lines.append('  Current-date flow confirmation unavailable.')
        if len(rows)>6: lines.append(f'{len(rows)-6} more in Scanner Workspace; no candidates removed from the website.')
        sections.append('\n'.join(lines))
    return sections


def follow_through(db, as_of):
    plan=load_state(db,f'morning:{as_of}')
    labels=plan.get('labels',{})
    if not labels: return 'Morning-plan comparison unavailable: no verified delivered baseline was saved.'
    rows=db.execute(text('''WITH latest AS (SELECT index_name,date,value,LAG(value) OVER(PARTITION BY index_name ORDER BY date) previous
        FROM india.index_value_history WHERE source='NIFTY_INDICES_OFFICIAL' AND date<=:day)
        SELECT index_name,(value/NULLIF(previous,0)-1)*100 change FROM latest WHERE date=:day'''),{'day':as_of}).mappings().all()
    values={r['index_name']:r['change'] for r in rows if r['change'] is not None}
    nifty=values.get('Nifty 50')
    if nifty is None: return 'Follow-through unavailable: same-day official Nifty close missing.'
    lines=['Morning plan → today’s completed-session relative move', 'Morning ranking is a multi-day view; this is only today’s follow-through.']
    for name,label in labels.items():
        if name not in values:
            lines.append(f'• {name}: matching close unavailable');continue
        relative=float(values[name]-nifty)
        aligned=relative>0 if label=='LEADING' else relative<0
        lines.append(f"{'✅' if aligned else '⚠️'} {name}: vs Nifty {relative:+.2f}pp · morning {label.lower()}")
    return '\n'.join(lines)


def daily_review(db, token, as_of):
    policy=get_or_create_market_pulse_policy(db)
    if not token or not policy.enabled: return {'status':'DISABLED'}
    verified=db.execute(text("SELECT 1 FROM india.market_refresh_runs WHERE pipeline_key='daily_market_refresh' AND market_date=:day AND status='COMPLETED' LIMIT 1"),{'day':as_of}).scalar()
    if not verified: return {'status':'WAITING_FOR_VERIFIED_REFRESH'}
    scope=f'daily-review:{as_of}'
    frozen=load_state(db,scope)
    if not frozen:
        message=f'🌙 JOVADO • Daily Review\nData as of: {as_of:%d-%m-%Y}\n\n'+follow_through(db,as_of)+'\n\n🔎 NEW SCANNER MATCHES\n'+'\n\n'.join(scanner_changes(db,as_of))+'\n\nCompleted research only; check liquidity, current flow and the chart before a decision. Not a trade call.'
        frozen={'message':message}
        save_state(db,scope,frozen)
    return {'status':'READY',**_deliver_event(db,token,policy,event_key=scope,category='DAILY_REVIEW',message=frozen['message'])}


def watchlist_setup_changes(db, token, now):
    """Only saved, recent observed transitions; no historical replay or levels."""
    base=get_or_create_market_pulse_policy(db)
    if not token or not base.enabled: return {'status':'DISABLED'}
    policy=SimpleNamespace(personal_enabled=base.personal_enabled,group_enabled=False)
    state=load_state(db,'setup-alerts')
    if not state:
        save_state(db,'setup-alerts',{'started_at':now.isoformat()})
        return {'status':'BASELINE_ONLY'}
    since=max(datetime.fromisoformat(state['started_at']),now-timedelta(minutes=15))
    rows=db.execute(text('''SELECT e.* FROM india.setup_monitor_events e JOIN india.manual_watchlist_items w USING(symbol)
        WHERE e.observed_at>:since AND e.observed_at<=:now AND e.previous_state IS NOT NULL
        AND e.transition_kind<>'INITIALIZED' ORDER BY e.observed_at DESC LIMIT 20'''),{'since':since,'now':now}).mappings().all()
    results=[]
    for row in rows:
        if row['current_state'] in ('UNAVAILABLE','INSUFFICIENT_DATA'):
            continue
        lane_changes=row['payload'].get('lane_changes',[])
        if row['previous_state']==row['current_state'] and not any(
            change.get('previous') and change['previous'].get('state')!=(change.get('current') or {}).get('state') for change in lane_changes):
            continue  # Price-level-only changes are not this alert workflow.
        as_of=row['payload'].get('analysis_as_of')
        # Never call detection time the candle time; unavailable lineage is excluded.
        if not as_of: continue
        stamp=datetime.fromisoformat(as_of).astimezone(INDIA_TIME)
        candles=[]
        for lane in lane_changes:
            current=lane.get('current') or {}
            if current.get('confirmed_through'):
                end=datetime.fromisoformat(current['confirmed_through']).astimezone(INDIA_TIME)
                candles.append(f"{lane.get('timeframe')}: {end:%d-%m-%Y %H:%M}")
        message=f"🔔 JOVADO • {row['symbol']} WATCHLIST SETUP\nObserved: {row['observed_at'].astimezone(INDIA_TIME):%d-%m-%Y %H:%M} IST\nAnalysis as of: {stamp:%d-%m-%Y %H:%M} IST\nConfirmed candles: {', '.join(candles) or 'Unavailable'}\n\n{row['previous_state']} → {row['current_state']}\nSaved setup transition — review the current chart. No order or price-level instruction."
        results.append(_deliver_event(db,token,policy,event_key='setup-transition:'+row['transition_id'],category='WATCHLIST_SETUP_CHANGE',message=message))
    return {'status':'READY','events':results}
