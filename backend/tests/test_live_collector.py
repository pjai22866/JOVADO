from copy import deepcopy
from datetime import datetime, timedelta, timezone

from app.services import live_quote_bus as bus
from app.services import home_intelligence as intel
from app.services.live_market_history import valid_closed_bar
from app.services.home_live_projection import project_quotes

NOW=datetime(2026,10,28,5,0,tzinfo=timezone.utc)


def payload(now=NOW, **fields):
    return {'fullFeed':{'marketFF':{'ltpc':{'ltp':102,'cp':100,'ltt':str(int(now.timestamp()*1000))},**fields}}}


def test_stream_normalization_preserves_actual_time_and_missing_fields():
    row=bus.normalise_feed('x',payload(vtt='500',atp=101,oi='150'),int(NOW.timestamp()*1000))
    assert row['last_trade_time']==NOW.isoformat()
    assert row['net_change']==2 and row['volume']==500 and row['average_price']==101
    assert row['_oi_as_of']==NOW.isoformat()
    assert 'volume' not in bus.normalise_feed('x',payload(),int(NOW.timestamp()*1000))
    assert bus.normalise_feed('x',payload(NOW-timedelta(minutes=6)),int(NOW.timestamp()*1000)) is None
    assert bus.normalise_feed('x',payload(NOW+timedelta(seconds=1)),int(NOW.timestamp()*1000)) is None


def test_ltpc_does_not_freshen_old_full_fields(monkeypatch):
    monkeypatch.setattr(bus,'_quotes',{})
    old=NOW-timedelta(minutes=3)
    row=bus.normalise_feed('x',payload(old,vtt=500,atp=101),int(old.timestamp()*1000))
    bus.put({'x':row},received=NOW)
    row=bus.normalise_feed('x',payload(),int(NOW.timestamp()*1000))
    bus.put({'x':row},received=NOW)
    current=bus.read(['x'],now=NOW)['x']
    assert current['_volume_as_of']==old.isoformat()
    projected=project_quotes([{'symbol':'X','upstox_instrument_key':'x'}],[],[],{'x':current},NOW)['stocks'][0]
    assert projected['volume'] is None and projected['vwap'] is None
    assert projected['above_vwap'] is None


def test_shared_rest_fallback_is_backed_off_and_disabled_is_legacy(monkeypatch):
    monkeypatch.setattr(bus,'_quotes',{})
    monkeypatch.setattr(bus,'_attempts',{})
    monkeypatch.setattr(bus,'_enabled',False)
    assert bus.shared_quotes(['x'],{}) is None
    monkeypatch.setattr(bus,'_enabled',True)
    calls=[]
    def fail(*args,**kwargs):
        calls.append(1)
        raise ValueError('provider down')
    monkeypatch.setattr(bus.httpx,'get',fail)
    assert bus.shared_quotes(['x'],{})=={}
    assert bus.shared_quotes(['x'],{})=={}
    assert calls==[1]


def test_only_actual_closed_regular_session_minute_bars_are_saved():
    bar={'interval':'I1','ts':int((NOW-timedelta(minutes=1)).timestamp()*1000),
         'open':100,'high':103,'low':99,'close':102,'vol':10}
    assert valid_closed_bar(bar,NOW)
    for change in ({'ts':int(NOW.timestamp()*1000)},{'low':105},{'vol':-1},{'interval':'1d'},{'close':float('nan')}):
        assert not valid_closed_bar({**bar,**change},NOW)
    assert not valid_closed_bar(bar,NOW+timedelta(minutes=6))


def stock(**kw):
    return {'symbol':'X','as_of':NOW.isoformat(),'change_pct':2,'above_vwap':True,
            'relative_volume':2,'vs_nifty_pp':1,'turnover_proxy':20000000,**kw}


def test_participation_does_not_call_missing_volume_accumulation():
    daily={'as_of':'2026-10-27','observation':'ACCUMULATION_CONFIRMED'}
    assert intel.classify_pressure(stock(),daily)['state']=='ACCUMULATION_WATCH'
    result=intel.classify_pressure(stock(relative_volume=None),daily)
    assert result['state']=='NEUTRAL' and 'same-time volume' in result['missing']
    assert intel.classify_pressure(stock(),{'as_of':'2026-10-27','observation':'DISTRIBUTION_WARNING'})['state']=='CONFLICT'


def test_wrong_daily_date_cannot_confirm_live_pressure():
    snapshot={'stocks':[stock()], 'universe_date':'2026-10-27'}
    result=intel.intelligence(snapshot,{'X':{'as_of':'2026-10-26','observation':'ACCUMULATION_CONFIRMED'}},[],NOW)
    assert result['lanes']['BUYING_PRESSURE']['count']==1
    assert result['lanes']['ACCUMULATION_WATCH']['count']==0


def test_watchlist_needs_distinct_observations_and_resets_after_gap(monkeypatch):
    monkeypatch.setattr(intel,'_watch',{})
    monkeypatch.setattr(intel,'_watch_day',None)
    monkeypatch.setattr(intel,'_events',[])
    def row(at,state):
        return {'symbol':'X','as_of':at.isoformat(),'above_vwap':state=='BUYING_PRESSURE',
                'pressure':{'state':state,'reasons':['observed']}}
    assert intel.watch_transitions([row(NOW,'BUYING_PRESSURE')],['X'],NOW)==[]
    assert intel.watch_transitions([row(NOW,'BUYING_PRESSURE')],['X'],NOW+timedelta(seconds=10))==[]
    t=NOW+timedelta(seconds=20)
    assert intel.watch_transitions([row(t,'BUYING_PRESSURE')],['X'],t)==[]
    t+=timedelta(seconds=20)
    assert intel.watch_transitions([row(t,'SELLING_PRESSURE')],['X'],t)==[]
    t+=timedelta(seconds=20)
    events=intel.watch_transitions([row(t,'SELLING_PRESSURE')],['X'],t)
    assert len(events)==1 and events[0]['from']=='BUYING_PRESSURE'
    # An outage is a new baseline, not a retrospectively inferred transition.
    t+=timedelta(minutes=3)
    intel.watch_transitions([row(t,'BUYING_PRESSURE')],['X'],t)
    t+=timedelta(seconds=20)
    assert len(intel.watch_transitions([row(t,'BUYING_PRESSURE')],['X'],t))==1


def test_watchlist_vwap_cross_uses_explicit_labels_not_neutral_to_neutral(monkeypatch):
    monkeypatch.setattr(intel,'_watch',{})
    monkeypatch.setattr(intel,'_watch_day',None)
    monkeypatch.setattr(intel,'_events',[])
    for i,above in enumerate([False,False,True,True]):
        t=NOW+timedelta(seconds=i*20)
        events=intel.watch_transitions([{'symbol':'X','as_of':t.isoformat(),'above_vwap':above,
            'pressure':{'state':'NEUTRAL','reasons':[]}}],['X'],t)
    assert events[0]['from']=='BELOW_VWAP' and events[0]['to']=='ABOVE_VWAP'


def test_resource_guard_pauses_heavy_work_then_recovers(monkeypatch):
    from app.services import live_market_collector as collector
    times=iter([0,5,10,15,20,25,30,35,40,45])
    cpu=iter([0,3,6,9,9.1,9.2,9.3,9.4,9.5,9.6])
    monkeypatch.setattr(collector.time,'monotonic',lambda:next(times))
    monkeypatch.setattr(collector.ResourceBudget,'used',staticmethod(lambda:next(cpu)))
    from types import SimpleNamespace
    monkeypatch.setattr(collector.resource,'getrusage',lambda *a:SimpleNamespace(ru_maxrss=0))
    budget=collector.ResourceBudget()
    for i in range(3):metrics=budget.sample()
    assert metrics['mode']=='CONSERVING'
    for i in range(6):metrics=budget.sample()
    assert metrics['mode']=='BALANCED'


def test_moderate_stable_cpu_does_not_starve_history_after_a_load_spike(monkeypatch):
    from app.services import live_market_collector as collector
    times=iter([0,5,10,15,20,25,30])
    cpu=iter([0,3,6,9,10.5,12,13.5])  # 60% spike, then a stable 30%.
    monkeypatch.setattr(collector.time,'monotonic',lambda:next(times))
    monkeypatch.setattr(collector.ResourceBudget,'used',staticmethod(lambda:next(cpu)))
    from types import SimpleNamespace
    monkeypatch.setattr(collector.resource,'getrusage',lambda *a:SimpleNamespace(ru_maxrss=0))
    budget=collector.ResourceBudget()
    for i in range(3):metrics=budget.sample()
    assert metrics['mode']=='CONSERVING' and metrics['history_interval_seconds'] is None
    for i in range(2):assert budget.sample()['history_interval_seconds'] is None
    metrics=budget.sample()
    assert metrics['mode']=='CONSERVING' and metrics['history_interval_seconds']==120


def test_history_pauses_immediately_above_budget_even_before_conserving(monkeypatch):
    from app.services import live_market_collector as collector
    times=iter([0,5]);cpu=iter([0,2])
    monkeypatch.setattr(collector.time,'monotonic',lambda:next(times))
    monkeypatch.setattr(collector.ResourceBudget,'used',staticmethod(lambda:next(cpu)))
    from types import SimpleNamespace
    monkeypatch.setattr(collector.resource,'getrusage',lambda *a:SimpleNamespace(ru_maxrss=0))
    result=collector.ResourceBudget().sample()
    assert result['mode']=='BALANCED' and result['history_interval_seconds'] is None


def test_history_progress_explains_pause_slow_completion_and_failed_retry(monkeypatch):
    from app.services import live_market_collector as collector
    monkeypatch.setattr(collector.time,'monotonic',lambda:100)
    state={'total':3,'done':['A'],'failed':[],'checked_at':NOW.isoformat()}
    metrics={'mode':'CONSERVING','history_interval_seconds':120}
    result=collector.history_schedule(state,metrics,NOW,50,connected=True,has_plan=True)
    assert result['status']=='SLOW' and result['pending']==2
    assert result['next_attempt_at']==(NOW+timedelta(seconds=70)).isoformat()
    assert result['last_progress_at']==state['checked_at']
    result=collector.history_schedule(state,{**metrics,'history_interval_seconds':None},NOW,50,connected=True,has_plan=True)
    assert result['status']=='PAUSED_LOAD' and result['next_attempt_at'] is None
    completed={**state,'done':['A','B','C']}
    assert collector.history_schedule(completed,metrics,NOW,50,connected=True,has_plan=True)['status']=='COMPLETE'
    failed={**state,'done':['A','B'],'failed':['C'],'retries':{'C':1}}
    assert collector.history_schedule(failed,metrics,NOW,50,connected=True,has_plan=True)['status']=='NEEDS_REVIEW'
    assert collector.history_schedule(state,metrics,NOW,50,connected=False,has_plan=True)['status']=='WAITING_LOGIN'


def test_completed_prior_day_queue_cannot_block_new_completed_session(monkeypatch):
    from app.services import live_market_collector as collector
    from app.services import market_data_freshness
    from datetime import date
    monkeypatch.setattr(market_data_freshness,'latest_completed_market_date',lambda now:(date(2026,10,27),None))
    plan={'history_symbols':[{'symbol':'A'},{'symbol':'B'}]}
    result=collector.queued_history(plan,{'through':'2026-10-26','done':['A','B'],'failed':[]},NOW)
    assert result['through']=='2026-10-27' and result['done']==[] and result['total']==2
    result=collector.queued_history(plan,{'through':'2026-10-27','done':['A','REMOVED'],'failed':[]},NOW)
    assert result['done']==['A']
