"""Daily 21:00 IST report using existing Market Pulse recipients and delivery ledger."""
from datetime import datetime,date,time
from pathlib import Path
import argparse,json,os
from sqlalchemy import select
from app.services.market_data_freshness import INDIA_TIME,latest_completed_market_date
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.services.delivery_radar_image import radar_candidates,render_delivery_radar

OUTPUT=Path(os.environ.get('TRADON_DELIVERY_RADAR_DIR',str(Path.home()/'Library/Application Support/JOVADO/runtime/reports/delivery-radar')))


def session_gate(now):
    local=now.astimezone(INDIA_TIME)
    try:session=build_nse_capital_market_calendar(local.year).session_for(local.date())
    except ValueError:return 'CALENDAR_PENDING'
    if session is None:return 'NO_TRADING_SESSION'
    if local.time()<time(21):return 'BEFORE_SCHEDULE'
    if local.time()>time(23,30):return 'OUTSIDE_DELIVERY_WINDOW'
    expected,issue=latest_completed_market_date(local)
    return 'READY' if not issue and expected==local.date() else 'SESSION_PENDING'


def prepare_and_deliver(db,now,*,token=None,send=False,preview=False):
    from app.services.delivery_shortlist import get_delivery_shortlist
    from app.services.telegram_alerts import _deliver_event,_eligible_recipients,get_or_create_market_pulse_policy
    from app.db.models.telegram import TelegramDelivery
    if send and preview:raise ValueError('Preview images cannot be sent as scheduled reports')
    if not preview:
        gate=session_gate(now)
        if gate!='READY':return {'status':gate,'sent':0}
    data=get_delivery_shortlist(db,refresh=True,now=now)
    if data['status']!='READY' or (not preview and data['as_of']!=str(now.astimezone(INDIA_TIME).date())):
        return {'status':'DATA_PENDING','available_session':data['as_of'],'sent':0}
    OUTPUT.mkdir(parents=True,exist_ok=True)
    state=OUTPUT/'last-delivered.json'
    previous=json.loads(state.read_text()) if state.exists() else None
    same_session_delivered=bool(previous and previous.get('session')==data['as_of'])
    if previous and previous['session']>=data['as_of']:previous=None
    # Reuse exactly the same rendered bytes/previous baseline on retries.
    manifest=OUTPUT/f"delivery-radar-{data['as_of']}.json"
    prefix='preview-' if preview else ''
    layout_version='butter-lemon-rotation-v2'
    if not preview and manifest.exists():
        saved=json.loads(manifest.read_text())
        if saved.get('layout_version')!=layout_version:raise ValueError('Prepared report layout differs; inspect existing delivery before replacing it')
        files=[OUTPUT/name for name in saved['files']]
        pages=tuple(p.read_bytes() for p in files);changes=saved['changes']
    else:
        pages,changes=render_delivery_radar(data,previous,preview)
        files=[]
        for i,page in enumerate(pages,1):
            path=OUTPUT/f"{prefix}delivery-radar-{data['as_of']}-{i}.png";path.write_bytes(page);files.append(path)
        if not preview:manifest.write_text(json.dumps({'layout_version':layout_version,'files':[p.name for p in files],'changes':changes}))
    result={'status':'PREVIEW' if preview else 'READY','session':data['as_of'],'pages':len(pages),'files':[str(p) for p in files],'candidates':len(radar_candidates(data)),'changes':changes,'sent':0}
    if not send:return result
    policy=get_or_create_market_pulse_policy(db)
    if not policy.enabled:return {**result,'status':'POLICY_DISABLED'}
    recipients=_eligible_recipients(db,policy)
    if not recipients:return {**result,'status':'NO_ENABLED_RECIPIENTS'}
    if not token:return {**result,'status':'TOKEN_NOT_CONFIGURED'}
    keys=[];sent=0
    for i in range(0,len(pages),10):
        key=f"delivery-radar:{data['as_of']}:part-{i//10+1}";keys.append(key)
        uncertain=list(db.scalars(select(TelegramDelivery.status).where(TelegramDelivery.event_key==key,TelegramDelivery.recipient_id.in_([r.recipient_id for r in recipients]),TelegramDelivery.status.in_(['UNKNOWN','SENDING']))))
        if uncertain:return {**result,'status':'DELIVERY_REVIEW','sent':sent}
        chunk=pages[i:i+10]
        outcome=_deliver_event(db,token,policy,event_key=key,category='DELIVERY_RADAR',message=f"TradON · Delivery Rotation & Radar\nCompleted NSE session: {data['as_of']}\nButter Lemon · seasonality + Daily/Weekly context · T2T excluded\nAll sustained candidates are retained. Full chart checks are on TradON.\nResearch watch, not an entry instruction.",**({'photo':chunk[0]} if len(chunk)==1 else {'album':chunk}))
        sent+=outcome['sent']
    statuses=list(db.scalars(select(TelegramDelivery.status).where(TelegramDelivery.event_key.in_(keys),TelegramDelivery.recipient_id.in_([r.recipient_id for r in recipients]))))
    complete=len(statuses)==len(keys)*len(recipients) and all(s=='SENT' for s in statuses)
    if complete and not same_session_delivered:
        payload={'session':data['as_of'],'sectors':data.get('sector_radar',[]),'previous_session':(previous or {}).get('session'),'previous_sectors':(previous or {}).get('sectors',[]),'stocks':[{'symbol':r['symbol'],'review':r['review_category']} for r in radar_candidates(data)]}
        tmp=state.with_suffix('.tmp');tmp.write_text(json.dumps(payload));tmp.replace(state)
    return {**result,'status':'DELIVERED' if complete else 'DELIVERY_REVIEW','sent':sent}


def main():
    p=argparse.ArgumentParser();p.add_argument('--preview',action='store_true');p.add_argument('--send',action='store_true');args=p.parse_args()
    from app.db.base import SessionLocal
    from app.core.config import settings
    token=settings.telegram_bot_token.get_secret_value() if args.send and settings.telegram_bot_token else None
    with SessionLocal() as db:r=prepare_and_deliver(db,datetime.now(INDIA_TIME),token=token,send=args.send,preview=args.preview)
    if args.send:
        from app.services.telegram_intraday_monitor import save_state
        with SessionLocal() as db:save_state(db,'worker:delivery',{'checked_at':datetime.now(INDIA_TIME).isoformat(),'result':r})
    print(json.dumps(r))

if __name__=='__main__':main()
