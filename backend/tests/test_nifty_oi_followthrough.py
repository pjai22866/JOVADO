from app.services.nifty_oi_followthrough import continuation,window

def test_continuation_normalizes_different_durations_and_reversals():
    hour={'call_change':120,'put_change':-60}
    result=continuation(hour,{'call_change':40,'put_change':-20},follow_minutes=15)
    assert result['status']=='CONTINUES' and result['pace']=='faster'
    assert continuation(hour,{'call_change':10,'put_change':-5},follow_minutes=15)['pace']=='slower'
    assert continuation(hour,{'call_change':-1,'put_change':1})['status']=='REVERSED'
    assert continuation(hour,{'call_change':1,'put_change':1})['status']=='MIXED'
    assert continuation(hour,None)['status']=='PENDING'
    assert continuation(hour,hour,follow_minutes=0)['status']=='PENDING'

def test_rollover_or_missing_strikes_does_not_become_continuation():
    old={'expiry':'2026-12-01','strikes':{'100':[10,10]},'observed_at':'x','support_strike':100,'resistance_strike':100,'pcr':1}
    assert window(old,{**old,'expiry':'2026-12-08'}) is None
    assert window(old,{**old,'strikes':{'105':[10,10]}}) is None
