from datetime import datetime,timedelta
from io import BytesIO
from PIL import Image
from app.services.nifty_quarter_data import candle_evidence,premium_rows
from app.services.nifty_quarter_pulse import due_stage,state_key
from app.services.hourly_pulse import IST

def test_capture_report_final_close_and_nontrading_gates():
    opened=datetime(2026,11,26,9,15,tzinfo=IST)
    assert due_stage(opened)[0]=='capture'
    assert due_stage(opened+timedelta(minutes=15))[0]=='capture'
    assert due_stage(opened+timedelta(minutes=17))[0]=='report'
    assert due_stage(opened+timedelta(minutes=23)) is None
    close=opened.replace(hour=15,minute=30)
    assert due_stage(close+timedelta(minutes=2))[2]==close
    assert due_stage(close+timedelta(minutes=8)) is None
    assert due_stage(datetime(2026,11,28,9,32,tzinfo=IST)) is None
    assert due_stage(datetime(2026,11,24,9,32,tzinfo=IST)) is None
    assert 'nifty-15m:2026-11-26:0930' in state_key(opened+timedelta(minutes=15),'telegram')

def fixture():
    opened=datetime(2026,11,26,9,15,tzinfo=IST)
    values=[(100,105,98,103),(103,107,101,106),(106,110,104,109)]
    fives=[dict(ts=opened+i*timedelta(minutes=5),open=o,high=h,low=l,close=c,volume=10) for i,(o,h,l,c) in enumerate(values)]
    quarters=[dict(ts=opened,open=100,high=110,low=98,close=109,volume=30)]
    return opened,fives,quarters

def test_exact_three_five_minute_bars_and_duplicates_not_invented():
    opened,fives,quarters=fixture();boundary=opened+timedelta(minutes=15)
    evidence=candle_evidence(fives,quarters,opened,boundary)
    assert evidence['fifteen'][0]['status']=='MATCHED' and evidence['hour_slots']==1 and not evidence['hour_complete']
    assert evidence['hour']['close']==109
    assert not candle_evidence(fives[:-1],quarters,opened,boundary)['latest_ready']
    assert not candle_evidence(fives+[fives[0]],quarters,opened,boundary)['latest_ready']
    assert candle_evidence(fives,[{**quarters[0],'close':108}],opened,boundary)['fifteen'][0]['status']=='DIFFERENT'

def test_premium_identity_expiry_spread_and_cumulative_volume_reset():
    old={'key':'a','strike':100,'side':'call','expiry':'2026-12-01','ltp':10,'volume':100,'oi':200,'iv':20}
    now={**old,'ltp':12,'volume':130,'oi':210,'iv':19,'bid_price':11,'ask_price':12}
    result=premium_rows({'spot':100,'contracts':{'a':now}},{'contracts':{'a':old}})[0]
    assert abs(result['premium_pct']-20)<1e-8 and result['volume_interval']==30
    assert result['oi_change']==10 and result['iv_change']==-1 and result['spread']==1
    reset=premium_rows({'spot':100,'contracts':{'a':{**now,'volume':90,'bid_price':13}}},{'contracts':{'a':old}})[0]
    assert reset['volume_interval'] is None and reset['spread'] is None
    rolled=premium_rows({'spot':100,'contracts':{'a':{**now,'expiry':'2026-12-08'}}},{'contracts':{'a':old}})[0]
    assert rolled['premium_pct'] is None and not rolled['aligned']
    new=premium_rows({'spot':100,'contracts':{'b':{**now,'key':'b'}}},{'contracts':{'a':old}})[0]
    assert new['premium_pct'] is None

def test_renderer_missing_option_data_is_image_not_fabricated_chain():
    from app.services.nifty_quarter_image import render
    opened,fives,quarters=fixture();boundary=opened+timedelta(minutes=15)
    report={'boundary':boundary.isoformat(),'opened':opened.isoformat(),'candles':candle_evidence(fives,quarters,opened,boundary),'chain':{},'premiums':[]}
    assert Image.open(BytesIO(render(report))).size==(1500,1620)


def test_schedule_activation_does_not_replay_a_boundary_before_install(monkeypatch):
    from app.services.nifty_quarter_pulse import run
    monkeypatch.setenv('TRADON_NIFTY15_NOT_BEFORE','2026-11-26T10:00:00+05:30')
    assert run(None,datetime(2026,11,26,9,47,tzinfo=IST))['status']=='AWAITING_FIRST_BOUNDARY'


def test_stored_report_reuses_same_delivery_key(monkeypatch):
    from app.services import nifty_quarter_pulse as pulse
    from types import SimpleNamespace
    boundary=datetime(2026,11,26,10,0,tzinfo=IST)
    monkeypatch.delenv('TRADON_NIFTY15_NOT_BEFORE',raising=False)
    monkeypatch.setattr(pulse,'load_state',lambda db,key:{'report':{'sentinel':True}})
    monkeypatch.setattr(pulse,'get_or_create_market_pulse_policy',lambda db:SimpleNamespace(enabled=True))
    monkeypatch.setattr('app.services.nifty_quarter_image.render',lambda report:b'png')
    keys=[]
    monkeypatch.setattr(pulse,'_deliver_event',lambda *args,**kwargs:keys.append(kwargs['event_key']) or {'sent':0,'skipped':1})
    for offset in (2,3):pulse.run(None,boundary+timedelta(minutes=offset),send=True,token='test')
    assert keys==[state_key(boundary,'telegram')]*2
