"""One bounded streaming connection, minute persistence and low-priority catch-up.

Enabled by the desktop launcher. No orders or Telegram sends. A PostgreSQL
lease prevents a second API process from opening another collector connection.
"""
from collections import OrderedDict
from datetime import datetime,timedelta,timezone
import json,os,resource,sys,time
from threading import Lock,Thread
from urllib.parse import urlparse
import httpx
from sqlalchemy import text
from app.db.base import SessionLocal,engine
from app.services import live_quote_bus as bus
from app.services.market_data_freshness import INDIA_TIME

_lock=Lock()
_runtime={'state':'OFF','connected':False,'resource':{},'history':{}}
_bars=OrderedDict()
_plan={}
_client=None
_owner=False


class ResourceBudget:
    def __init__(self):
        self.last=time.monotonic();self.cpu=self.used();self.high=0;self.low=0;self.headroom=0;self.conserving=False
    @staticmethod
    def used():
        value=resource.getrusage(resource.RUSAGE_SELF)
        return value.ru_utime+value.ru_stime
    def sample(self):
        now=time.monotonic();used=self.used();elapsed=max(now-self.last,.001)
        cpu=max(0,100*(used-self.cpu)/elapsed)
        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/(1024*1024 if sys.platform=='darwin' else 1024)
        high=cpu>35 or rss>900
        self.high=self.high+1 if high else 0
        self.low=self.low+1 if cpu<28 and rss<800 else 0
        self.headroom=self.headroom+1 if cpu<32 and rss<800 else 0
        if self.high>=3:self.conserving=True
        if self.low>=6:self.conserving=False
        self.last,self.cpu=now,used
        return {'cpu_one_core_percent':round(cpu,1),'process_peak_rss_mb':round(rss,1),
            'mode':'CONSERVING' if self.conserving else 'BALANCED',
            'history_interval_seconds':None if high or self.conserving and self.headroom<3 else 120 if self.conserving else 45,
            'scope':'Whole API process CPU, not temperature. History pauses above 35% CPU / 900 MB peak RSS; stable headroom permits one slow request per 120s, balanced cadence is 45s.'}


def history_schedule(state, metrics, now, last_attempt, *, connected, has_plan):
    """Separate a resource pause from a finished/failed queue without invented ETA."""
    total=state.get('total',0)
    done=len(state.get('done',[]));failed=state.get('failed',[])
    pending=max(0,total-done-len(failed))
    retryable=sum(state.get('retries',{}).get(s,0)<1 for s in failed)
    interval=metrics.get('history_interval_seconds')
    status,reason='WAITING','Preparing the history queue.'
    if has_plan and total and done>=total:
        status,reason='COMPLETE','The queued history requests completed; per-stock RVOL still requires five complete historical sessions.'
    elif has_plan and total and not pending and not retryable:
        status,reason='NEEDS_REVIEW','Some history requests still failed after their bounded retry.'
    elif not connected:status,reason='WAITING_LOGIN','History resumes with an active Upstox login.'
    elif not 8<=now.astimezone(INDIA_TIME).hour<20:status,reason='WAITING_HOURS','Background catch-up resumes between 08:00 and 20:00 IST.'
    elif not has_plan:status,reason='WAITING_PLAN','Waiting for the mapped priority/watchlist queue.'
    elif interval is None:status,reason='PAUSED_LOAD','Live quotes have priority; waiting for stable CPU and memory headroom.'
    elif metrics.get('mode')=='CONSERVING':status,reason='SLOW','Live quotes have priority; history continues at one request per 120 seconds while headroom remains stable.'
    else:status,reason='READY','History continues at one request per 45 seconds while resource headroom permits.'
    active=status in ('SLOW','READY')
    wait=max(0,interval-(time.monotonic()-last_attempt)) if active else None
    return {**state,'status':status,'reason':reason,'pending':pending,'failed_count':len(failed),
        'retryable':retryable,'request_interval_seconds':interval if active else None,
        'next_attempt_at':(now+timedelta(seconds=wait)).isoformat() if wait is not None else None,
        'last_progress_at':state.get('checked_at')}


def queued_history(plan, state, now):
    """A completed yesterday queue cannot prevent today's catch-up."""
    from app.services.market_data_freshness import latest_completed_market_date
    day,note=latest_completed_market_date(now)
    if not day or note:return None
    symbols={r['symbol'] for r in plan.get('history_symbols',[])}
    if state.get('through')!=str(day):
        state={'through':str(day),'done':[],'failed':[],'retries':{},'stored':0}
    return {**state,'total':len(symbols),
        'done':[s for s in state.get('done',[]) if s in symbols],
        'failed':[s for s in state.get('failed',[]) if s in symbols]}


def load_plan():
    with SessionLocal() as db:
        watched=set(db.execute(text('SELECT symbol FROM india.manual_watchlist_items')).scalars())
        rows=[dict(r) for r in db.execute(text('''SELECT p.symbol,s.upstox_instrument_key
            FROM india.prices p JOIN india.nse_symbols s USING(symbol)
            WHERE p.date=(SELECT max(date) FROM india.prices) AND s.upstox_instrument_key IS NOT NULL
            ORDER BY p.close*p.volume DESC NULLS LAST,p.symbol''')).mappings()]
        rows.sort(key=lambda r:r['symbol'] not in watched)
        indices=[dict(r) for r in db.execute(text('SELECT index_name,upstox_instrument_key FROM india.indices WHERE upstox_instrument_key IS NOT NULL')).mappings()]
        future_symbols=set(db.execute(text("SELECT DISTINCT symbol FROM india.fo_oi WHERE date=(SELECT max(date) FROM india.fo_oi) AND instrument IN ('STF','FUTSTK')")).scalars())
    indices.append({'index_name':'India VIX','upstox_instrument_key':'NSE_INDEX|India VIX'})
    from app.services.home_market_sources import _master
    futures={};now=datetime.now(timezone.utc).timestamp()*1000
    for r in _master('NSE'):
        symbol=r.get('underlying_symbol')
        if symbol in future_symbols and r.get('instrument_type')=='FUT' and (r.get('expiry') or 0)>now:
            if symbol not in futures or r['expiry']<futures[symbol]['expiry']: futures[symbol]=r
    full=list(dict.fromkeys([r['upstox_instrument_key'] for r in indices]+[r['instrument_key'] for r in futures.values()]+[r['upstox_instrument_key'] for r in rows[:500]]))[:900]
    ltpc=[r['upstox_instrument_key'] for r in rows if r['upstox_instrument_key'] not in set(full)][:max(0,1400-len(full))]
    return {'full':full,'ltpc':ltpc,'symbols':{r['upstox_instrument_key']:r['symbol'] for r in rows},
        'history_symbols':[r for i,r in enumerate(rows) if i<150 or r['symbol'] in watched],
        'watchlist':sorted(watched),'futures':len(futures)}


def on_message(ws,message):
    # Decode only; no DB/indicator work on the socket thread.
    from app.services.live_market_decode import decode_market_frame
    from app.engines.data.upstox.quotes import quote_timestamp
    try:
        payload=decode_market_frame(message)
        event=quote_timestamp(payload.get('currentTs'))
        now=datetime.now(timezone.utc)
        if not event or not 0<=(now-event).total_seconds()<=60:return
        rows={}
        for key,feed in payload.get('feeds',{}).items():
            parsed=bus.normalise_feed(key,feed,payload['currentTs'])
            if parsed: rows[key]=parsed
            symbol=_plan.get('symbols',{}).get(key)
            if not symbol:continue
            body=(feed.get('fullFeed',{}).get('marketFF') or {})
            from app.services.live_market_history import valid_closed_bar
            for bar in body.get('marketOHLC',{}).get('ohlc',[]):
                if not valid_closed_bar(bar,event):continue
                stamp=quote_timestamp(bar['ts'])
                item={'symbol':symbol,'timeframe':'1minute','ts':stamp,
                    **{k:float(bar[k]) for k in ('open','high','low','close')},
                    'volume':float(bar['vol']),'source':'upstox_v3','fetched_at':now}
                with _lock:
                    _bars[(symbol,stamp)]=item
                    while len(_bars)>5000:_bars.popitem(last=False)
        bus.put(rows,received=now)
        if rows:bus.set_status(state='STREAMING')
        status=bus.status()
        bus.set_status(last_message_at=now.isoformat(),messages=status['messages']+1)
    except Exception:
        bus.set_status(decode_issue='A provider message could not be validated')


def connect(token,plan):
    import ssl,websocket
    response=httpx.get('https://api.upstox.com/v3/feed/market-data-feed/authorize',
        headers={'Authorization':f'Bearer {token}'},timeout=10)
    response.raise_for_status()
    url=response.json()['data']['authorized_redirect_uri']
    parsed=urlparse(url)
    if parsed.scheme!='wss' or not parsed.hostname or not (parsed.hostname=='upstox.com' or parsed.hostname.endswith('.upstox.com')):
        raise ValueError('Unexpected feed host')
    def opened(ws):
        for mode in ('full','ltpc'):
            if plan[mode]:ws.send(json.dumps({'guid':'jovado-'+mode,'method':'sub',
                'data':{'mode':mode,'instrumentKeys':plan[mode]}}).encode(),opcode=websocket.ABNF.OPCODE_BINARY)
        bus.set_status(state='CONNECTED_WAITING',connected=True,subscriptions=len(plan['full'])+len(plan['ltpc']))
    def closed(*args):bus.set_status(state='RECONNECT_WAIT',connected=False)
    client=websocket.WebSocketApp(url,on_open=opened,on_message=on_message,
        on_error=lambda *args:closed(),on_close=closed)
    # The bundled SDK disables TLS verification in connect(). Use its protobuf
    # schema only; the socket below verifies both CA and hostname.
    Thread(target=lambda:client.run_forever(sslopt={'cert_reqs':ssl.CERT_REQUIRED,'check_hostname':True},
        ping_interval=30,ping_timeout=10),daemon=True,name='jovado-market-stream').start()
    return client


def flush_bars():
    from app.services.live_market_history import save_bars
    with _lock: rows=list(_bars.values())
    if not rows:return
    save_bars(rows)
    with _lock:
        for row in rows:
            key = row['symbol'], row['ts']
            if _bars.get(key) is row:
                del _bars[key]


def catch_up_one(plan):
    """One historical request; caller enforces adaptive cadence and resources."""
    from app.services.live_market_history import read_state,write_state,save_bars,valid_closed_bar
    from app.engines.data.upstox.candles import fetch_historical_candles
    from app.services.market_data_freshness import latest_completed_market_date
    day,note=latest_completed_market_date()
    if not day or note:return
    state=read_state('minute-history')
    if state.get('through')!=str(day): state={'through':str(day),'done':[],'failed':[],'stored':0,'retries':{}}
    state['stored']=max(0,state.get('stored',0))
    # One retry after the first pass, with the same 45-second request budget.
    if not any(r['symbol'] not in state['done']+state['failed'] for r in plan['history_symbols']):
        retry=[s for s in state['failed'] if state.get('retries',{}).get(s,0)<1]
        if retry:
            symbol=retry[0];state['failed'].remove(symbol)
            state.setdefault('retries',{})[symbol]=1
    pending=[r for r in plan['history_symbols'] if r['symbol'] not in state['done']+state['failed']]
    if not pending:return state
    item=pending[0]
    try:
        with SessionLocal() as db:
            bars=fetch_historical_candles(db,item['upstox_instrument_key'],'minutes','1',day-timedelta(days=14),day)
        now=datetime.now(timezone.utc)
        clean=[]
        for r in bars:
            if r['ts'].astimezone(INDIA_TIME).date()>day:continue
            bar={**r,'interval':'I1','ts':int(r['ts'].timestamp()*1000),'vol':r['volume']}
            # Validate shape/session separately; old bars are not live quotes.
            if not valid_closed_bar(bar,r['ts']+timedelta(minutes=1)):continue
            clean.append({'symbol':item['symbol'],'timeframe':'1minute',**r,'source':'upstox_v3','fetched_at':now})
        if not clean:raise ValueError('No valid closed minute history returned')
        inserted=save_bars(clean)
        state['done'].append(item['symbol']);state['stored']+=inserted
    except Exception: state['failed'].append(item['symbol'])
    state.update(total=len(plan['history_symbols']),pending=len(pending)-1,checked_at=datetime.now(timezone.utc).isoformat())
    write_state('minute-history',state)
    return state


def runtime_status():
    with _lock:return {**_runtime,'stream':bus.status(),'scope':'Balanced local collector; no temperature guarantee. Mac must remain awake. Global sources use their own refresh loop.'}


def run_collector(stop):
    global _client,_plan,_owner
    budget=ResourceBudget();plan_at=token_at=retry_at=project_at=save_at=history_at=global_at=0
    bars_saved_at = 0
    failures=0;bearer=None
    try:
        with engine.connect() as lease:
            if not lease.execute(text('SELECT pg_try_advisory_xact_lock(748392204)')).scalar():
                with _lock:_runtime['state']='OTHER_PROCESS_OWNS_COLLECTOR'
                return
            _owner=True;bus.enable(True)
            from app.services.home_breadth import session_state,breadth_snapshot
            from app.services.home_market_sources import market_snapshot
            from app.services.live_market_history import persist_observation,write_state,read_state
            from app.engines.data.upstox.auth import get_active_token
            history_state=read_state('minute-history')
            while not stop.is_set():
                now=datetime.now(timezone.utc);tick=time.monotonic();day,opened,note=session_state(now)
                try:
                    metrics=budget.sample()
                    with _lock:_runtime.update(resource=metrics,checked_at=now.isoformat())
                    if tick-global_at>=120:
                        market_snapshot();global_at=tick  # Independent of NSE open/closed.
                    if tick-token_at>=60:
                        with SessionLocal() as db:
                            token=get_active_token(db);fresh=token.access_token if token else None
                        if fresh!=bearer:
                            if _client:_client.close();_client=None
                            bearer=fresh;retry_at=0
                        token_at=tick
                    if bearer and (not _plan or tick-plan_at>900) and 8<=now.astimezone(INDIA_TIME).hour<20:
                        from app.services.home_coverage import refresh_cash_mapping
                        refresh_cash_mapping(now)
                        fresh_plan=load_plan();plan_at=tick
                        if _client and any(fresh_plan[k]!=_plan.get(k) for k in ('full','ltpc')):
                            _client.close();_client=None;retry_at=0
                        _plan=fresh_plan
                    if _bars and (not opened or tick - bars_saved_at >= 30):
                        flush_bars()
                        bars_saved_at = tick
                    if not opened or not bearer:
                        if _client:_client.close();_client=None
                        bus.set_status(state='CLOSED' if not opened else 'LOGIN_REQUIRED',connected=False)
                    elif tick>=retry_at and (_client is None or not bus.status()['connected']):
                        if _client:_client.close()
                        if not _plan or tick-plan_at>900:
                            _plan=load_plan();plan_at=tick
                        _client=connect(bearer,_plan);retry_at=tick+60
                    cadence=30 if budget.conserving else 10
                    if opened and tick-project_at>=cadence:
                        snapshot=breadth_snapshot();project_at=tick
                        if tick-save_at>=60 and snapshot.get('usable'):
                            persist_observation(snapshot,now);save_at=tick
                            intel=snapshot.get('intelligence') or {}
                            write_state('watchlist-live',{'as_of':now.isoformat(),'session_date':day,
                                'rows':intel.get('watchlist',[]),'events':intel.get('watchlist_changes',[])})
                    queue=queued_history(_plan,history_state,now)
                    progress=history_schedule(queue or history_state,metrics,now,history_at,
                        connected=bool(bearer),has_plan=bool(_plan))
                    if queue is None:
                        progress.update(status='WAITING_CALENDAR',reason='Verified completed NSE session is unavailable.',next_attempt_at=None)
                    with _lock:_runtime['history']=progress
                    interval=progress.get('request_interval_seconds')
                    if queue is not None and progress['status'] in ('READY','SLOW') and tick-history_at>=interval:
                        history_at=tick
                        with _lock:_runtime['history']={**progress,'status':'RUNNING','next_attempt_at':None,'reason':'Fetching one stock history batch; live stream remains separate.'}
                        result=catch_up_one(_plan)
                        history_state=result or history_state
                        progress=history_schedule(queued_history(_plan,history_state,now) or history_state,
                            metrics,datetime.now(timezone.utc),history_at,connected=bool(bearer),has_plan=True)
                        with _lock:_runtime['history']=progress
                    with _lock:_runtime.update(state=bus.status()['state'],connected=bus.status()['connected'])
                    if tick%60<6:write_state('runtime',runtime_status())
                    failures=0
                except Exception:
                    failures+=1;retry_at=tick+min(300,30*2**min(failures,3))
                    with _lock:_runtime['last_issue']='Collector work paused after a source or database error; bounded retry.'
                if stop.wait(5):break
    except Exception:
        with _lock:_runtime['state']='DATABASE_UNAVAILABLE'
    finally:
        if _client:_client.close();_client=None
        try:flush_bars()
        except Exception:pass  # Last successful persisted bars remain intact.
        bus.enable(False);bus.set_status(connected=False,state='STOPPED');_owner=False


def start_collector(stop):
    worker=Thread(target=run_collector,args=(stop,),daemon=True,name='jovado-live-collector')
    worker.start();return worker
