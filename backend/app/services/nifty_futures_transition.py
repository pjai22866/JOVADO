"""Same-contract futures price/OI states per adjacent 15m, not option-chain sums."""
from datetime import datetime,timedelta
from app.services.hourly_pulse import IST,futures_changes


def capture(headers,boundary):
    from app.services.home_market_sources import _master,number
    from app.services.hourly_pulse_futures import fetch_futures
    choices=[]
    for row in _master('NSE'):
        expiry=number(row.get('expiry'));key=row.get('instrument_key')
        if row.get('underlying_symbol')!='NIFTY' or row.get('segment')!='NSE_FO' or row.get('instrument_type')!='FUT' or not expiry or not key:continue
        day=datetime.fromtimestamp(expiry/1000,IST).date()
        if day>=boundary.date():choices.append((day,str(key)))
    if not choices:return {}
    day,key=min(choices);rows=fetch_futures(headers,{key:{'name':'NIFTY','expiry':str(day)}})
    return {k:v for k,v in rows.items() if boundary-timedelta(seconds=30)<=datetime.fromisoformat(v['stamp'])<boundary+timedelta(minutes=2)}


def classify(before,after):
    rows=futures_changes(before or {},after or {})
    rows=[r for r in rows.values() if r['name']=='NIFTY']
    return rows[0] if len(rows)==1 else None


def transition(hour,intervals):
    current=intervals[-1].get('state') if intervals else None
    if not hour:return {'status':'PENDING','text':'Hourly futures baseline pending; no positioning transition inferred'}
    if not intervals:return {'status':'BASELINE','text':'Hour closed: '+hour['position']+'; next 15m observation pending'}
    if not current:return {'status':'PENDING','text':'Latest 15m futures price/OI snapshot missing or contract changed'}
    if (hour['instrument_key'],hour['expiry'])!=(current['instrument_key'],current['expiry']):return {'status':'PENDING','text':'Futures contract changed; positioning comparison pending'}
    pos=current['position'];base=hour['position'];prior=intervals[-2].get('state') if len(intervals)>1 else None
    if pos=='Mixed' or base=='Mixed':return {'status':'MIXED','text':'Price or OI is flat; positioning is Mixed, not a confirmed directional shift'}
    count=0
    for item in reversed(intervals):
        state=item.get('state')
        if not state or state['position']!=pos or state['instrument_key']!=current['instrument_key'] or state['expiry']!=current['expiry']:break
        count+=1
    if pos==base:
        status='RETURNED' if prior and prior['position']!=base else 'HOLDS'
        text='Returned to' if status=='RETURNED' else 'Still follows'
        return {'status':status,'consecutive':count,'text':text+' hourly '+base+' • latest '+str(count)+' consecutive 15m interval(s)'}
    if count>=2:return {'status':'CONTINUES','consecutive':count,'text':base+' → '+pos+' • shift continues for '+str(count)+' consecutive 15m intervals'}
    if len(intervals)>1 and not prior:return {'status':'PENDING_CONTINUITY','consecutive':1,'text':pos+' observed versus hourly '+base+'; previous 15m missing'}
    changed=bool(prior and prior['position']!=base and prior['position']!=pos)
    return {'status':'CHANGED_AGAIN' if changed else 'NEW_SHIFT','consecutive':1,
            'text':('Changed again: ' if changed else 'New shift: ')+base+' → '+pos+' • first 15m observation'}


def collect(db,opened,boundary):
    from app.services.nifty_quarter_pulse import state_key
    from app.services.hourly_pulse import state_key as hourly_key
    from app.services.telegram_intraday_monitor import load_state
    def read(at):
        payload=load_state(db,state_key(at,'capture'));futures=payload.get('futures') or {}
        if not futures and at>=opened and (at-opened)%timedelta(hours=1)==timedelta():
            futures=load_state(db,hourly_key(at,'derivatives')).get('futures') or {}
        result={}
        for key,row in futures.items():
            if row.get('name')!='NIFTY':continue
            try:stamp=datetime.fromisoformat(row['stamp'])
            except (KeyError,TypeError,ValueError):continue
            if at-timedelta(seconds=30)<=stamp<at+timedelta(minutes=2):result[key]=row
        return result
    anchor=opened+((boundary-opened)//timedelta(hours=1))*timedelta(hours=1)
    hour=classify(read(anchor-timedelta(hours=1)),read(anchor)) if anchor-timedelta(hours=1)>=opened else None
    intervals=[];at=anchor
    while at<boundary:
        end=at+timedelta(minutes=15)
        intervals.append({'start':at.isoformat(),'end':end.isoformat(),'state':classify(read(at),read(end))});at=end
    latest=classify(read(boundary-timedelta(minutes=15)),read(boundary)) if boundary-timedelta(minutes=15)>=opened else None
    return {'latest_interval':latest,'hour_start':(anchor-timedelta(hours=1)).isoformat(),'hour_end':anchor.isoformat(),'hour':hour,
            'intervals':intervals,'summary':transition(hour,intervals),
            'scope':'Nifty futures quote price + OI on identical contract / expiry; spot price action separate'}
