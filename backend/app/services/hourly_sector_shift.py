"""Presentation evidence from adjacent saved hourly reports; no scanner changes."""
from datetime import datetime, timedelta
from math import isfinite

def valid(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v)
def sector_shift(history):
    current=history[-1] if history else {};previous=history[-2] if len(history)>1 else {}
    try:
        adjacent=datetime.fromisoformat(current['boundary'])-datetime.fromisoformat(previous['boundary'])==timedelta(hours=1)
    except (ValueError,KeyError,TypeError):adjacent=False
    now={r['name']:r for r in current.get('sector_rotation',[]) if valid(r.get('relative_pp'))}
    old={r['name']:r for r in previous.get('sector_rotation',[]) if valid(r.get('relative_pp'))} if adjacent else {}
    common=set(now)&set(old)
    ranks=lambda rows:{name:i+1 for i,name in enumerate(sorted(common,key=lambda n:(-rows[n]['relative_pp'],n)))}
    nr,pr=ranks(now),ranks(old)
    groups={k:[] for k in ('gaining','holding','fading','recovering','unchanged','pending')}
    for name,row in now.items():
        item={'name':name,'hour_pct':row.get('move'),'relative':row['relative_pp'],'prior_rank':pr.get(name),'rank':nr.get(name)}
        if name not in common:groups['pending'].append(item);continue
        delta=round(row['relative_pp']-old[name]['relative_pp'],8);item['relative_change']=delta
        key='gaining' if delta>0 and row['relative_pp']>0 else 'recovering' if delta>0 else 'fading' if delta<0 else 'holding' if row['relative_pp']>0 else 'unchanged'
        # Count consecutive completed observations only; missing hours or sector data break the streak.
        streak=0;last=None
        for snapshot in reversed(history):
            point=datetime.fromisoformat(snapshot['boundary'])
            if last and last-point!=timedelta(hours=1):break
            sector=next((r for r in snapshot.get('sector_rotation',[]) if r['name']==name),{})
            if not valid(sector.get('relative_pp')) or sector['relative_pp']<=0:break
            streak+=1;last=point
        item['outperformance_hours']=streak;groups[key].append(item)
    for rows in groups.values():rows.sort(key=lambda r:-abs(r.get('relative_change',0)))
    if not common:summary='Hourly sector comparison pending; current snapshot establishes the baseline.'
    else:
        names=lambda key:', '.join(r['name'].removeprefix('Nifty ') for r in groups[key][:2]) or 'None'
        summary=f"Gaining: {names('gaining')} • Fading: {names('fading')} • Recovering: {names('recovering')}"
    return {'groups':groups,'summary':summary,'compared':len(common),'current_covered':len(now),
            'rank_scope':'Same sectors in adjacent hourly snapshots; relative to Nifty'}


def daily_continuity(dates,values,name,benchmark='Nifty 50'):
    """Daily returns on exact scheduled closes; missing dates never bridge a streak."""
    returns=[]
    for before,day in zip(dates,dates[1:]):
        prices=[values.get((n,d)) for n in (name,benchmark) for d in (before,day)]
        if all(valid(v) and v>0 for v in prices):
            a,b,c,d=prices;delta=100*(b/a-d/c)
            returns.append((day,delta))
        else:returns.append((day,None))
    last5=returns[-5:];covered=sum(v is not None for _,v in last5)
    ahead=sum(v is not None and v>1e-8 for _,v in last5)
    streak=0;direction=None;truncated=False
    for _,v in reversed(returns):
        if v is None:truncated=True;break
        sign=1 if v>1e-8 else -1 if v< -1e-8 else 0
        if direction is None:direction=sign
        if sign!=direction or sign==0:break
        streak+=1
    if streak and streak==len(returns):truncated=True
    return {'as_of':str(dates[-1]) if dates else None,'streak':streak if direction is not None else None,
            'direction':direction,'streak_lower_bound':truncated and streak>0,
            'ahead_last5':ahead if covered==5 else None,'covered_last5':covered,'expected_last5':5}


def read_daily_continuity(db,session_date,names):
    from sqlalchemy import text
    from app.domains.technical_screener.ohlc import reference_dates
    try:dates=reference_dates(session_date,21)
    except ValueError:return {name:{'status':'CALENDAR_PENDING'} for name in names}
    rows=db.execute(text("""SELECT index_name,date,value FROM india.index_value_history
        WHERE date=ANY(:dates) AND index_name=ANY(:names) AND source='NIFTY_INDICES_OFFICIAL'"""),
        {'dates':dates,'names':list(set(names)|{'Nifty 50'})}).all()
    values={(n,d):float(v) for n,d,v in rows if v is not None}
    return {name:daily_continuity(dates,values,name) for name in names}


def daily_label(item):
    if item.get('streak') is None:return 'Daily history pending'
    n=item['streak'];direction=item.get('direction')
    streak=('At least ' if item.get('streak_lower_bound') else '')+str(n)+(' session ' if n==1 else ' sessions ')+('ahead' if direction==1 else 'behind' if direction==-1 else 'flat vs Nifty')
    five=f"{item['ahead_last5']}/5 ahead" if item.get('ahead_last5') is not None else f"5-day coverage {item.get('covered_last5',0)}/5"
    return streak+' • '+five


def shift_story(shift,daily):
    if not shift.get('compared'):return shift.get('summary','Hourly comparison pending')
    parts=[]
    for key in ('gaining','fading','recovering'):
        rows=shift.get('groups',{}).get(key) or []
        if not rows:continue
        row=rows[0];direction=daily.get(row['name'],{}).get('direction')
        text=({'gaining':'continues daily strength','fading':'loses prior daily strength','recovering':'rebounds; prior daily strength'} if direction==1 else
              {'gaining':'new recovery after daily weakness','fading':'daily weakness continues','recovering':'improves; daily weakness remains'} if direction==-1 else
              {'gaining':'gains this hour; daily history pending','fading':'fades this hour; daily history pending','recovering':'improves; daily history pending'})[key]
        parts.append(row['name'].removeprefix('Nifty ')+' '+text)
    return ' • '.join(parts) or 'Relative sector strength is unchanged in matched snapshots.'
