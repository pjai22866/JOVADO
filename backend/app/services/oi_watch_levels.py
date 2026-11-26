"""Full-chain major concentrations and explicitly scoped nearby OI watches."""
from app.services.hourly_pulse_insights import chain_totals

NEARBY_STRIKES_PER_SIDE=5

def levels(chain):
    chain=chain or {};metrics=chain_totals(chain)
    if not metrics:return {'valid':False,'near_support':None,'near_resistance':None,'major_put':None,'major_call':None,'max_pain':None,'scope':{},'expiry':chain.get('expiry')}
    spot=chain.get('spot');rows=[(float(k),v[0],v[1]) for k,v in chain['strikes'].items()]
    below=sorted((r for r in rows if spot is not None and r[0]<spot),reverse=True)[:NEARBY_STRIKES_PER_SIDE]
    above=sorted(r for r in rows if spot is not None and r[0]>spot)[:NEARBY_STRIKES_PER_SIDE]
    puts=[r for r in below if r[2]>0];calls=[r for r in above if r[1]>0]
    return {'valid':True,'near_support':max(puts,key=lambda r:(r[2],r[0]))[0] if puts else None,
            'near_resistance':max(calls,key=lambda r:(r[1],-r[0]))[0] if calls else None,
            'major_put':metrics.get('support_strike'),'major_call':metrics.get('resistance_strike'),
            'max_pain':metrics.get('max_pain'),'expiry':chain.get('expiry'),'spot':spot,
            'scope':{'below':[r[0] for r in below],'above':[r[0] for r in above]}}

def comparison(before,now):
    old,current=levels(before),levels(now)
    comparable=bool(old.get('valid') and current.get('valid') and before and now and before.get('expiry')==now.get('expiry') and before.get('strikes') and before['strikes'].keys()==now.get('strikes',{}).keys())
    additions={}
    if comparable:
        for leg,index,scope in (('call',0,'above'),('put',1,'below')):
            candidates=[]
            for strike in current['scope'][scope]:
                key=next(k for k in now['strikes'] if float(k)==strike)
                change=now['strikes'][key][index]-before['strikes'][key][index]
                if change>0:candidates.append({'strike':strike,'change':change})
            additions[leg]=max(candidates,key=lambda r:r['change']) if candidates else None
    return {'near_additions':additions,'previous':old if comparable else {},'current':current,'comparable':comparable,
            'near_window_changed':comparable and old['scope']!=current['scope'],
            'scope':'Strongest OI within five nearest returned strikes on each side of spot; current expiry'}

def shift_line(item,*,major=False):
    def n(v):return f'{v:,.0f}' if v is not None else 'Pending'
    old,now=item.get('previous',{}),item.get('current',{})
    fields=(('Major Put','major_put'),('Major Call','major_call')) if major else (('Near S','near_support'),('Near R','near_resistance'),('Max Pain','max_pain'))
    text=' • '.join(label+' '+n(old.get(k))+' → '+n(now.get(k)) for label,k in fields)
    if not item.get('comparable'):text+=' • Prior chain not comparable'
    elif not major and item.get('near_window_changed'):text+=' • Spot window changed'
    return text


def activity_line(item):
    if not item.get('comparable'):return 'Fresh nearby OI additions: prior aligned chain pending'
    if 'near_additions' not in item:return 'Fresh nearby OI additions: calculation pending'
    activity=item.get('near_additions') or {}
    def show(side):
        row=activity.get(side)
        return f"{row['strike']:,.0f} (+{row['change']/100000:.2f}L)" if row else 'no positive addition'
    return 'Fresh near-spot OI: Call '+show('call')+' / Put '+show('put')+' • Activity, not confirmed S/R'


def compact_lines(item):
    def n(v):return f'{v:,.0f}' if v is not None else '—'
    old,now=item.get('previous',{}),item.get('current',{})
    near='Near S '+n(old.get('near_support'))+' → '+n(now.get('near_support'))+' / R '+n(old.get('near_resistance'))+' → '+n(now.get('near_resistance'))
    pain='MP '+n(old.get('max_pain'))+' → '+n(now.get('max_pain'))+' • 5 strikes/side'
    if not item.get('comparable'):pain+=' • Prior pending'
    elif item.get('near_window_changed'):pain+=' • Window moved'
    additions=item.get('near_additions')
    if additions is None:activity='Fresh nearby OI: Pending'
    else:
        def leg(key):
            row=additions.get(key)
            return n(row['strike'])+f" +{row['change']/100000:.2f}L" if row else 'no addition'
        activity='Fresh OI C '+leg('call')+' / P '+leg('put')
    major='Major P '+n(old.get('major_put'))+' → '+n(now.get('major_put'))+' / C '+n(old.get('major_call'))+' → '+n(now.get('major_call'))
    return [near,pain,activity,major]
