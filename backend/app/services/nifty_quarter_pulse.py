"""Separate, deduplicated 15-minute Nifty image; preserves existing hourly job."""
from datetime import datetime,timedelta
import argparse,json,logging,os
from app.core.config import settings
from app.db.base import SessionLocal
from app.domains.market_data.equity_sessions import EquitySessionPolicy,IST
from app.engines.data.upstox.candles import _auth_headers,NotConnectedError
from app.services.telegram_intraday_monitor import load_state,save_state
from app.services.telegram_alerts import _deliver_event,get_or_create_market_pulse_policy
from app.services.nifty_quarter_data import QUARTER,capture_chain,build_report

log=logging.getLogger(__name__)

def state_key(boundary,kind):return f'nifty-15m:{boundary:%Y-%m-%d:%H%M}:{kind}'

def due_stage(now):
    now=now.astimezone(IST)
    try:session=EquitySessionPolicy().resolve('',now.date(),instrument_type='index')
    except ValueError:return None
    opened,closed=session.opens_at,session.continuous_close
    if opened.strftime('%H:%M')!='09:15' or now<opened or now>=closed+timedelta(minutes=8):return None
    boundary=min(closed,opened+((now-opened)//QUARTER)*QUARTER)
    elapsed=now-boundary
    if timedelta()<=elapsed<timedelta(minutes=2):return 'capture',opened,boundary
    if boundary>opened and timedelta(minutes=2)<=elapsed<timedelta(minutes=8):return 'report',opened,boundary
    return None


def run(db,now,*,send=False,token=None):
    not_before=os.environ.get('TRADON_NIFTY15_NOT_BEFORE')
    if not_before and now<datetime.fromisoformat(not_before):return {'status':'AWAITING_FIRST_BOUNDARY'}
    due=due_stage(now)
    if not due:return {'status':'OUTSIDE_WINDOW'}
    stage,opened,boundary=due;key=state_key(boundary,stage)
    stored=load_state(db,key)
    needs_capture=stage=='capture' and (not stored.get('chain') or not stored.get('futures'))
    if not stored or needs_capture:
        try:headers=_auth_headers(db)
        except NotConnectedError:return {'status':'UPSTOX_NOT_CONNECTED'}
        if stage=='capture':
            previous=load_state(db,state_key(boundary-timedelta(minutes=5),'capture'))
            if not previous:previous=load_state(db,state_key(boundary-QUARTER,'capture'))
            # Same-day expiry chosen by the provider; never carry a previous-day snapshot.
            expiry=(previous.get('chain') or {}).get('expiry')
            from concurrent.futures import ThreadPoolExecutor
            from app.services.nifty_futures_transition import capture as capture_future
            with ThreadPoolExecutor(max_workers=2) as pool:
                options_job=pool.submit(lambda:stored['chain']) if stored.get('chain') else pool.submit(capture_chain,headers,boundary,expiry)
                future_job=pool.submit(lambda:stored['futures']) if stored.get('futures') else pool.submit(capture_future,headers,boundary)
                try:chain=options_job.result()
                except Exception:chain=None;log.warning('Nifty option capture pending')
                try:futures=future_job.result()
                except Exception:futures={};log.warning('Nifty futures capture pending')
            observed=datetime.now(IST)
            if not boundary<=observed<boundary+timedelta(minutes=2):return {'status':'CAPTURE_WINDOW_EXPIRED'}
            if not chain and not futures:return {'status':'SNAPSHOT_PENDING'}
            stored={'chain':chain,'futures':futures,'boundary':boundary.isoformat()};save_state(db,key,stored)
        else:
            current=load_state(db,state_key(boundary,'capture')).get('chain')
            previous=load_state(db,state_key(boundary-QUARTER,'capture')).get('chain')
            # Dated prior-day reference is shared with the existing validated hourly collector.
            prior=load_state(db,f'nifty-15m:{opened:%Y-%m-%d}:prior')
            if not prior:
                from app.services.market_data_freshness import latest_completed_market_date
                from app.services.hourly_pulse_evidence import previous_day_levels
                day,issue=latest_completed_market_date(opened)
                if not issue:
                    prior={'date':str(day),'levels':previous_day_levels(db,day,headers).get('Nifty 50',{})}
                    if prior['levels']:save_state(db,f'nifty-15m:{opened:%Y-%m-%d}:prior',prior)
            report=build_report(headers,opened,boundary,current,previous,(prior.get('levels') or {}).get('close'),prior.get('levels'))
            from app.services.nifty_oi_followthrough import collect
            report['oi_followthrough']=collect(db,opened,boundary,current)
            from app.services.nifty_futures_transition import collect as collect_positions
            report['futures_transition']=collect_positions(db,opened,boundary)
            session=EquitySessionPolicy().resolve('',boundary.date(),instrument_type='index')
            report['closing_stub']=boundary>=session.continuous_close and not report['candles']['hour_complete']
            if not report['candles']['latest_ready']:return {'status':'LATEST_5M_CANDLES_PENDING'}
            stored={'report':report};save_state(db,key,stored)
    result={'status':'STORED','key':key}
    if stage=='report' and send:
        policy=get_or_create_market_pulse_policy(db)
        if not policy.enabled or not token:return {**result,'delivery':'DISABLED'}
        from app.services.nifty_quarter_image import render
        result['delivery']=_deliver_event(db,token,policy,event_key=state_key(boundary,'telegram'),
            category='NIFTY_QUARTER_PULSE',message=f'TradON • Nifty 15m Pulse • {boundary:%d %b %Y %H:%M} IST\n15m futures positioning / completed-hour shifts • Nearby OI levels • Option snapshots may lag',photo=render(stored['report']))
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--send',action='store_true');args=parser.parse_args()
    token=settings.telegram_bot_token.get_secret_value() if args.send and settings.telegram_bot_token else None
    with SessionLocal() as db:
        now=datetime.now(IST);result=run(db,now,send=args.send,token=token)
        save_state(db,'worker:nifty-15m',{'checked_at':now.isoformat(),'result':result})
        print(json.dumps(result))
