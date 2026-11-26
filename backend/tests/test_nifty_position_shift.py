from app.services.nifty_futures_transition import classify,transition
from app.services.oi_watch_levels import levels,comparison,shift_line

def state(position):return {'position':position,'instrument_key':'NSE_FO|1','expiry':'2026-12-29'}
def intervals(*names):return [{'state':state(n) if n else None} for n in names]

def test_adjacent_intervals_not_cumulative_determine_confirmation():
    hour=state('Long buildup')
    assert transition(hour,intervals('Long unwinding'))['status']=='NEW_SHIFT'
    assert transition(hour,intervals('Long unwinding','Long unwinding'))['consecutive']==2
    assert transition(hour,intervals('Long unwinding','Short covering'))['status']=='CHANGED_AGAIN'
    assert transition(hour,intervals('Long unwinding','Long buildup'))['status']=='RETURNED'
    assert transition(hour,intervals(None,'Long unwinding'))['status']=='PENDING_CONTINUITY'
    assert transition(hour,intervals('Long unwinding',None))['status']=='PENDING'
    assert transition(hour,[])['status']=='BASELINE'

def test_same_future_contract_price_and_oi_required():
    old={'a':{'name':'NIFTY','expiry':'2026-12-29','price':100,'oi':100}}
    new={'a':{'name':'NIFTY','expiry':'2026-12-29','price':99,'oi':90}}
    assert classify(old,new)['position']=='Long unwinding'
    assert classify(old,{'b':new['a']}) is None
    assert classify(old,{'a':{**new['a'],'expiry':'2027-01-01'}}) is None
    shifted=intervals('Long unwinding');shifted[0]['state']['instrument_key']='NSE_FO|2'
    assert transition(state('Long buildup'),shifted)['status']=='PENDING'

def chain():
    # Major concentrations outside five nearest strikes remain separate from nearby watches.
    rows={str(float(k)):[1,1] for k in range(70,135,5)}
    rows['20.0']=[1,1000];rows['200.0']=[1000,1];rows['95.0']=[2,20];rows['105.0']=[30,2]
    return {'spot':100,'expiry':'2026-12-01','strikes':rows}

def test_nearby_and_major_levels_are_not_the_same_rule():
    c=chain();v=levels(c)
    assert v['major_put']==20 and v['major_call']==200
    assert v['near_support']==95 and v['near_resistance']==105
    new={**c,'strikes':{k:list(v) for k,v in c['strikes'].items()}}
    new['strikes']['110.0'][0]=50
    shifted=comparison(c,new)
    assert shifted['current']['near_resistance']==110
    assert '105 → 110' in shift_line(shifted)
    assert shifted['current']['major_call']==200
    assert not comparison(c,{**new,'expiry':'2026-12-08'})['comparable']
    assert 'Spot window changed' in shift_line(comparison(c,{**c,'spot':110}))
