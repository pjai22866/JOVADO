from datetime import datetime, timedelta, timezone

from app.services import home_breadth as service

NOW=datetime(2026,10,26,5,tzinfo=timezone.utc)

def quote(change,stamp=NOW):
    return {'last_price':100,'net_change':change,'last_trade_time':stamp.isoformat()}

def test_today_counts_do_not_include_old_missing_invalid_or_duplicate_quotes():
    quotes={'a':quote(1),'b':quote(-1),'c':quote(0),'old':quote(0,NOW-timedelta(days=3)),
        'future':quote(1,NOW+timedelta(seconds=1)),'stale':quote(1,NOW-timedelta(minutes=6)),
        'invalid':{**quote(1),'last_price':float('nan')},'badref':quote(101)}
    result=service.count_quotes([*quotes,'missing','a'],quotes,NOW,universe=12,universe_date='2026-10-23')
    assert (result['advances'],result['declines'],result['unchanged'])==(1,1,1)
    assert result['covered']==3 and result['excluded']==9
    assert result['usable'] and result['status']=='PARTIAL'
    assert result['session_date']=='2026-10-26' and result['universe_date']=='2026-10-23'

def test_last_friday_never_becomes_monday_unchanged_or_monday_breadth():
    result=service.count_quotes(['a'],{'a':quote(0,NOW-timedelta(days=3))},NOW,universe=1,universe_date='2026-10-23')
    assert result['status']=='UNAVAILABLE' and not result['usable']
    assert result['unchanged']==0 and result['as_of'] is None

def test_counts_use_provider_previous_close_change_not_intraday_open():
    result=service.count_quotes(['a'],{'a':{**quote(1),'ohlc':{'open':110}}},NOW,universe=1,universe_date='2026-10-23')
    assert result['advances']==1 and result['status']=='READY'

def test_weekend_closed_and_holiday_are_not_live():
    for now in (datetime(2026,10,25,5,tzinfo=timezone.utc),datetime(2026,10,20,5,tzinfo=timezone.utc)):
        assert not service.session_state(now)[1]

def test_polling_is_single_flight_and_backed_off(monkeypatch):
    starts=[]
    class Thread:
        def __init__(self,**kwargs): pass
        def start(self): starts.append(1)
    for key,value in (('_busy',False),('_attempted',0),('_updated',0),('_value',None)):
        monkeypatch.setattr(service,key,value)
    monkeypatch.setattr(service,'Thread',Thread)
    monkeypatch.setattr(service,'monotonic',lambda:1000)
    monkeypatch.setattr(service,'session_state',lambda now:('2026-10-26',True,None))
    assert service.breadth_snapshot()['cache_status']=='WARMING'
    service.breadth_snapshot()
    assert starts==[1]
    service._busy=False
    service.breadth_snapshot()
    assert starts==[1]

def test_previous_day_or_expired_cache_cannot_be_usable(monkeypatch):
    monkeypatch.setattr(service,'_busy',True)
    monkeypatch.setattr(service,'_updated',1000)
    monkeypatch.setattr(service,'monotonic',lambda:1050)
    monkeypatch.setattr(service,'session_state',lambda now:('2026-10-26',True,None))
    monkeypatch.setattr(service,'_value',{'usable':True,'session_date':'2026-10-23'})
    assert not service.breadth_snapshot()['usable']
    service._value={'usable':True,'session_date':'2026-10-26'}
    monkeypatch.setattr(service,'monotonic',lambda:1201)
    assert not service.breadth_snapshot()['usable']


def test_acquisition_failure_is_explicit_and_does_not_leak_credentials(monkeypatch):
    def fail():
        raise ValueError('secret credential must not appear')
    monkeypatch.setattr(service,'_collect',fail)
    monkeypatch.setattr(service,'_value',None)
    monkeypatch.setattr(service,'_failure',None)
    monkeypatch.setattr(service,'_busy',True)
    monkeypatch.setattr(service,'_updated',1000)
    monkeypatch.setattr(service,'_attempted',1000)
    monkeypatch.setattr(service,'monotonic',lambda:1001)
    monkeypatch.setattr(service,'session_state',lambda now:('2026-10-26',True,None))
    service._refresh()
    result=service.breadth_snapshot()
    assert not result['usable'] and result['status']=='UNAVAILABLE'
    assert 'secret' not in str(result)
