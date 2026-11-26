"""Nifty NR image alerts after 5m / 15m closes; independent of quarterly report timing."""
from datetime import datetime,timedelta
from urllib.parse import quote
import argparse,json,logging,os
import httpx
from sqlalchemy import text
from app.core.config import settings
from app.db.base import SessionLocal
from app.domains.market_data.equity_sessions import EquitySessionPolicy,IST
from app.engines.data.upstox.candles import _auth_headers,NotConnectedError,INTRADAY_CANDLE_URL,_parse_candles
from app.services.hourly_pulse import _bar_for
from app.services.nifty_nr_patterns import evaluate
from app.services.telegram_intraday_monitor import load_state
from app.services.telegram_alerts import _deliver_event,get_or_create_market_pulse_policy

log=logging.getLogger(__name__)

def due(now):
    now=now.astimezone(IST)
    try:session=EquitySessionPolicy().resolve('',now.date(),instrument_type='index')
    except ValueError:return None
    opened,closed=session.opens_at,session.continuous_close
    if opened.strftime('%H:%M')!='09:15' or now<opened+timedelta(minutes=5) or now>=closed+timedelta(minutes=4):return None
    five=timedelta(minutes=5);boundary=min(closed,opened+((now-opened)//five)*five)
    return (opened,boundary) if timedelta(minutes=1)<=now-boundary<timedelta(minutes=4) else None


def write(db,scope,payload):
    db.execute(text('''INSERT INTO india.telegram_monitor_state(scope,payload,updated_at)
        VALUES(:scope,CAST(:payload AS jsonb),CURRENT_TIMESTAMP)
        ON CONFLICT(scope) DO UPDATE SET payload=EXCLUDED.payload,updated_at=EXCLUDED.updated_at'''),
        {'scope':scope,'payload':json.dumps(payload,default=str)})


def context(db,opened,boundary,direction):
    from app.services.nifty_quarter_pulse import state_key
    from app.services.nifty_futures_transition import collect
    reference=opened+((boundary-opened)//timedelta(minutes=15))*timedelta(minutes=15)
    if reference<=opened:return {'label':'Pending','text':'15m futures/OI reference building'}
    try:state=collect(db,opened,reference).get('latest_interval')
    except Exception:
        log.warning('NR OI context pending; retaining price pattern')
        return {'label':'Pending','text':'Futures/OI context unavailable; NR alert retained'}
    if not state:return {'label':'Pending','text':'No matching futures price/OI reference'}
    pos=state['position'];up=pos in ('Long buildup','Short covering');down=pos in ('Short buildup','Long unwinding')
    aligned=(direction=='UP' and up) or (direction=='DOWN' and down)
    label='Reference only' if not direction else 'Aligned reference' if aligned else 'Mixed reference'
    return {'label':label,'text':f'{pos} • 15m through {reference:%H:%M} IST • Px {state["price_pct"]:+.2f}% / OI {state["oi_pct"]:+.2f}%'}


def dispatch(db,token,policy,batch):
    from app.services.nifty_nr_image import render_pages
    pages=render_pages(batch['events'],batch['boundary'])
    for start in range(0,len(pages),10):
        chunk=pages[start:start+10];key=batch['key']+f':part:{start//10+1}'
        statuses=db.execute(text("SELECT status FROM india.telegram_deliveries WHERE event_key=:key"),{'key':key}).scalars().all()
        if any(s in ('SENDING','UNKNOWN') for s in statuses):return {'status':'DELIVERY_UNCERTAIN_REVIEW_REQUIRED'}
        result=_deliver_event(db,token,policy,event_key=key,category='NIFTY_NR_ALERT',
            message='TradON • Nifty NR5/NR7 • Closed-candle research alert\n'+batch['boundary'],
            photo=chunk[0] if len(chunk)==1 else None,album=tuple(chunk) if len(chunk)>1 else ())
        if result.get('failed') or not(result.get('sent') or result.get('skipped')):return {'status':'DELIVERY_PENDING',**result}
    write(db,batch['key'],{**batch,'complete':True});write(db,batch['pending_scope'],{});db.commit()
    return {'status':'DELIVERED_OR_ALREADY_RECORDED'}


def run(db,now,*,send=False,token=None):
    activation=os.environ.get('TRADON_NIFTY_NR_NOT_BEFORE')
    if activation and now<datetime.fromisoformat(activation):return {'status':'AWAITING_FIRST_BOUNDARY'}
    when=due(now)
    if not when:return {'status':'OUTSIDE_WINDOW'}
    opened,boundary=when;policy=get_or_create_market_pulse_policy(db)
    if send and (not token or not policy.enabled):return {'status':'DELIVERY_DISABLED'}
    prefix=f'nifty-nr:{boundary:%Y-%m-%d}';pending_scope=prefix+':pending'
    pending=load_state(db,pending_scope)
    if send and pending:
        if now-datetime.fromisoformat(pending['boundary'])>timedelta(minutes=15):
            write(db,pending['key'],{**pending,'status':'EXPIRED_UNDELIVERED'});write(db,pending_scope,{});db.commit()
        else:
            result=dispatch(db,token,policy,pending)
            if result['status']!='DELIVERED_OR_ALREADY_RECORDED':return result
    key=prefix+f':batch:{boundary:%H%M}';batch=load_state(db,key)
    if batch:
        if send and batch.get('events') and not batch.get('complete'):return dispatch(db,token,policy,batch)
        return {'status':'ALREADY_PROCESSED','key':key}
    try:headers=_auth_headers(db)
    except NotConnectedError:return {'status':'UPSTOX_NOT_CONNECTED'}
    events=[];states=[]
    with httpx.Client(headers=headers,timeout=6) as client:
        for minutes in (5,15):
            if (boundary-opened)%timedelta(minutes=minutes):continue
            url=INTRADAY_CANDLE_URL.format(instrument_key=quote('NSE_INDEX|Nifty 50',safe=''),unit='minutes',interval=minutes)
            try:rows=_parse_candles(client.get(url))
            except (httpx.HTTPError,ValueError,TypeError,KeyError):return {'status':'CANDLE_SOURCE_PENDING'}
            slots=[];at=opened
            while at+timedelta(minutes=minutes)<=boundary:
                slots.append({'start':at.isoformat(),'bar':_bar_for(rows,at)});at+=timedelta(minutes=minutes)
            if not slots or not slots[-1]['bar']:return {'status':'LATEST_CANDLE_PENDING'}
            scope=prefix+f':{minutes}:state';state,new=evaluate(slots,minutes,load_state(db,scope) or None)
            states.append((scope,state))
            for event in new:event['context']=context(db,opened,boundary,event.get('direction') if event['kind']=='RANGE_BROKEN' else None)
            events.extend(new)
    batch={'key':key,'boundary':boundary.isoformat(),'pending_scope':pending_scope,'events':events,'complete':not bool(events)}
    # State advance and frozen event batch commit together; crash cannot lose an emitted event.
    for scope,state in states:write(db,scope,state)
    write(db,key,batch)
    if events:write(db,pending_scope,batch)
    db.commit()
    if send and events:return dispatch(db,token,policy,batch)
    return {'status':'EVENTS_STORED' if events else 'NO_NEW_EVENTS','events':len(events),'key':key}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--send',action='store_true');args=parser.parse_args()
    token=settings.telegram_bot_token.get_secret_value() if args.send and settings.telegram_bot_token else None
    with SessionLocal() as db:
        now=datetime.now(IST);result=run(db,now,send=args.send,token=token)
        write(db,'worker:nifty-nr',{'checked_at':now.isoformat(),'result':result});db.commit();print(json.dumps(result))
