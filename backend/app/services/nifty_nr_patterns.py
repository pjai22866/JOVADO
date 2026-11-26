"""Strict same-session NR5 / NR7 and closed-candle range transitions."""
from copy import deepcopy
from decimal import Decimal
from datetime import datetime,timedelta


def narrow_tags(window):
    tags=[]
    for count in (5,7):
        bars=window[-count:]
        if len(bars)!=count or not all(bars):continue
        ranges=[Decimal(str(b['high']))-Decimal(str(b['low'])) for b in bars]
        if ranges[-1]>0 and all(ranges[-1]<v for v in ranges[:-1]):tags.append('NR'+str(count))
    return tags


def evaluate(slots,minutes,previous=None):
    """Restore state through missed checks, emit only the latest completed slot."""
    state=deepcopy(previous or {'armed':None,'broken':[],'cursor':None,'gap':False})
    events=[]
    for i,row in enumerate(slots):
        end=datetime.fromisoformat(row['start'])+timedelta(minutes=minutes)
        if state.get('cursor') and end<=datetime.fromisoformat(state['cursor']):continue
        if not previous and i!=len(slots)-1:continue  # Do not discover/replay old setups on installation.
        bar=row.get('bar');fresh=[]
        if not bar:
            state['gap']=True;state['cursor']=end.isoformat();continue
        def event(kind,setup,side=None):
            return {'kind':kind,'timeframe':minutes,'closed_at':end.isoformat(),'setup_at':setup['at'],
                    'tags':setup['tags'],'high':setup['high'],'low':setup['low'],'range':float(Decimal(str(setup['high']))-Decimal(str(setup['low']))),
                    'close':bar['close'],'direction':side,'observation_gap':bool(state.get('gap'))}
        remaining=[]
        for setup in state.get('broken',[]):
            if setup['low']<=bar['close']<=setup['high']:
                fresh.append(event('BACK_INSIDE',setup,setup.get('direction')));continue
            side='UP' if bar['close']>setup['high'] else 'DOWN'
            if side!=setup['direction']:
                fresh.append(event('RANGE_BROKEN',setup,side));setup['direction']=side
            remaining.append(setup)
        state['broken']=remaining
        setup=state.get('armed')
        if setup and (bar['close']>setup['high'] or bar['close']<setup['low']):
            side='UP' if bar['close']>setup['high'] else 'DOWN'
            fresh.append(event('RANGE_BROKEN',setup,side));state['broken'].append({**setup,'direction':side});state['armed']=None
        tags=narrow_tags([r.get('bar') for r in slots[:i+1]])
        if tags:
            setup={'at':end.isoformat(),'tags':tags,'high':bar['high'],'low':bar['low']}
            state['armed']=setup  # Latest unbroken compression replaces the older armed range.
            fresh.append(event('SETUP',setup))
        state['gap']=False;state['cursor']=end.isoformat()
        if i==len(slots)-1:events.extend(fresh)
    return state,events
