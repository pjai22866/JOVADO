"""Five / fifteen / sixty minute OI and completed-hour continuation evidence."""
from datetime import datetime,timedelta
from app.services.hourly_pulse import option_change

def window(before,after):
    if not before or not after:return None
    pair=option_change(before,after)
    if not pair:return None
    return {**pair,'call_change':sum(r['call'] for r in pair['strikes']),
            'put_change':sum(r['put'] for r in pair['strikes'])}

def continuation(hour,follow,hour_minutes=60,follow_minutes=15):
    if not hour or not follow or follow_minutes<=0:return {'status':'PENDING','text':'Completed-hour / subsequent snapshot comparison pending'}
    sign=lambda v:1 if v>0 else -1 if v<0 else 0
    a=[sign(hour[k]) for k in ('call_change','put_change')];b=[sign(follow[k]) for k in ('call_change','put_change')]
    if a==[0,0]:return {'status':'FLAT_BASELINE','text':'Prior completed hour had no net OI change'}
    if a==b:
        old=sum(abs(hour[k]) for k in ('call_change','put_change'))/hour_minutes
        now=sum(abs(follow[k]) for k in ('call_change','put_change'))/follow_minutes
        pace='faster' if now>old else 'slower' if now<old else 'unchanged'
        return {'status':'CONTINUES','pace':pace,'text':'Aggregate Call/Put OI pattern continues; net-change pace '+pace}
    if all(x and y==-x for x,y in zip(a,b)):return {'status':'REVERSED','text':'Call / Put net OI directions both reversed after the hour'}
    return {'status':'MIXED','text':'After-hour OI is mixed / changed; prior pattern is not fully continuing'}

def collect(db,opened,boundary,current):
    from app.services.nifty_quarter_pulse import state_key
    from app.services.telegram_intraday_monitor import load_state
    def read(at):
        chain=current if at==boundary else load_state(db,state_key(at,'capture')).get('chain')
        if not chain and at>=opened and (at-opened)%timedelta(hours=1)==timedelta():
            from app.services.hourly_pulse import state_key as hourly_key
            chain=load_state(db,hourly_key(at,'derivatives')).get('options',{}).get('Nifty 50')
        if not chain:return None
        try:observed=datetime.fromisoformat(chain['observed_at'])
        except (KeyError,ValueError,TypeError):return None
        return chain if at<=observed<at+timedelta(minutes=2) else None
    now=read(boundary)
    frames={str(m):window(read(boundary-timedelta(minutes=m)),now) if boundary-timedelta(minutes=m)>=opened else None for m in (5,15,60)}
    anchor=opened+((boundary-opened)//timedelta(hours=1))*timedelta(hours=1)
    previous=anchor-timedelta(hours=1)
    hour=window(read(previous),read(anchor)) if previous>=opened else None
    minutes=int((boundary-anchor).total_seconds()/60)
    follow=window(read(anchor),now) if minutes>0 else None
    strikes=[]
    for leg in ('call','put'):
        candidates=[r for r in (hour or {}).get('strikes',[]) if r[leg]!=0]
        if not candidates:continue
        peak=max(candidates,key=lambda r:abs(r[leg]))
        after=next((r[leg] for r in (follow or {}).get('strikes',[]) if r['strike']==peak['strike']),None)
        status='Pending' if after is None else 'Flat' if after==0 else 'Continues' if peak[leg]*after>0 else 'Reversed'
        strikes.append({'leg':leg,'strike':peak['strike'],'hour_change':peak[leg],'after_change':after,'status':status})
    return {'strike_followthrough':strikes,'frames':frames,'hour_start':previous.isoformat(),'hour_end':anchor.isoformat(),
            'completed_hour':hour,'after_hour':follow,'after_minutes':minutes,
            'continuation':continuation(hour,follow,follow_minutes=minutes)}


def window_agreement(frames):
    five,fifteen=frames.get('5'),frames.get('15')
    if not five or not fifteen:return '5m / 15m OI agreement pending until both exact snapshot windows are available.'
    sign=lambda v:1 if v>0 else -1 if v<0 else 0
    same=all(sign(five[k])==sign(fifteen[k]) for k in ('call_change','put_change'))
    return '5m and 15m net Call/Put OI directions '+('agree.' if same else 'differ; short-term OI is changing.')
