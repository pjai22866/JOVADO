from datetime import datetime
from zoneinfo import ZoneInfo
from io import BytesIO
from PIL import Image
import pytest
from app.services.delivery_radar_image import radar_candidates,radar_changes,render_delivery_radar
from app.services.delivery_radar_delivery import session_gate

IST=ZoneInfo('Asia/Kolkata')
def stock(i):return {'symbol':f'STOCK{i}','data_status':'READY','regime':'NORMAL','series':'EQ','continuity':{'label':'SUSTAINED_IMPROVEMENT'},'review_category':'BULLISH','sector':'Financial Services','windows':{str(n):{'weighted_pct':40+n/10} for n in (5,10,15,20)},'price_returns':{'5':3},'obv_trend':'RISING'}
def test_all_stocks_paginated_and_dimensions_are_approved():
    data={'rows':[stock(i) for i in range(54)],'counts':{'BULLISH':54},'as_of':'2026-11-20','sector_radar':[]}
    pages,changes=render_delivery_radar(data,preview=True)
    assert len(pages)==4
    assert changes['baseline'] and changes['new']==[]
    assert all(Image.open(BytesIO(p)).size==(1500,1620) for p in pages)

def test_delta_uses_previous_delivered_symbols_not_invented_history():
    c=radar_changes([stock(1),stock(2)],{'session':'2026-11-19','stocks':[{'symbol':'STOCK0'},{'symbol':'STOCK1'}]})
    assert c['new']==['STOCK2'] and c['continuing']==['STOCK1'] and c['removed']==['STOCK0']

def test_pending_or_spike_only_stock_not_in_sustained_queue():
    a=stock(1);b=stock(2);b['data_status']='PENDING';c=stock(3);c['continuity']['label']='SINGLE_DAY_SPIKE'
    assert radar_candidates({'rows':[a,b,c]})==[a]

@pytest.mark.parametrize('stamp,expected', [('2026-11-22T21:00:00','NO_TRADING_SESSION'),('2026-11-23T20:59:00','BEFORE_SCHEDULE'),('2026-11-23T21:00:00','READY'),('2026-11-24T21:00:00','NO_TRADING_SESSION'),('2026-11-23T23:31:00','OUTSIDE_DELIVERY_WINDOW')])
def test_schedule_does_not_send_previous_close_on_holidays(stamp,expected):
    assert session_gate(datetime.fromisoformat(stamp).replace(tzinfo=IST))==expected

def test_holiday_send_skips_before_reading_report_data(monkeypatch):
    from app.services.delivery_radar_delivery import prepare_and_deliver
    def fail(*args,**kwargs):raise AssertionError('No scan or send on holiday')
    monkeypatch.setattr('app.services.delivery_shortlist.get_delivery_shortlist',fail)
    assert prepare_and_deliver(None,datetime(2026,11,22,21,tzinfo=IST),token='test',send=True)['status']=='NO_TRADING_SESSION'

def test_old_close_is_never_delivered_as_today(monkeypatch):
    from app.services.delivery_radar_delivery import prepare_and_deliver
    monkeypatch.setattr('app.services.delivery_shortlist.get_delivery_shortlist',lambda *a,**k:{'status':'READY','as_of':'2026-11-20'})
    result=prepare_and_deliver(None,datetime(2026,11,23,21,tzinfo=IST),token='test',send=True)
    assert result['status']=='DATA_PENDING' and result['sent']==0

def test_preview_cannot_be_sent_as_daily_report():
    from app.services.delivery_radar_delivery import prepare_and_deliver
    with pytest.raises(ValueError,match='Preview'):
        prepare_and_deliver(None,datetime(2026,11,23,21,tzinfo=IST),send=True,preview=True)


def test_forced_delivery_is_excluded_even_if_an_input_mislabels_it_ready():
    a=stock(1);a['regime']='T2T';a['series']='BE'
    b=stock(2);b['series']='BZ'
    assert radar_candidates({'rows':[a,b]})==[]


def test_sector_rotation_uses_breadth_and_requires_previous_baseline():
    from app.services.delivery_rotation import sector_rotation
    current=[{'sector':'Banking','sustained':4,'evaluated':10}]
    assert sector_rotation(current)['sectors'][0]['rotation']=='BASELINE_PENDING'
    previous={'session':'2026-11-19','sectors':[{'sector':'Banking','sustained':2,'evaluated':10}]}
    item=sector_rotation(current,previous)['sectors'][0]
    assert item['rotation']=='BUILDING' and item['change_pp']==20
    assert sector_rotation([{'sector':'Banking','sustained':1,'evaluated':10}],previous)['sectors'][0]['rotation']=='FADING'
    assert sector_rotation([{'sector':'Banking','sustained':0,'evaluated':0}],previous)['sectors'][0]['rotation']=='BASELINE_PENDING'

def test_confirmed_retry_does_not_erase_previous_sector_baseline(tmp_path,monkeypatch):
    import json
    from types import SimpleNamespace
    from app.services import delivery_radar_delivery as module
    old={'session':'2026-11-23','previous_session':'2026-11-20','previous_sectors':[{'sector':'Banking','sustained':2,'evaluated':10}],'stocks':[{'symbol':'STOCK1'}]}
    state=tmp_path/'last-delivered.json';state.write_text(json.dumps(old));original=state.read_text()
    (tmp_path/'page.png').write_bytes(b'prepared image bytes')
    (tmp_path/'delivery-radar-2026-11-23.json').write_text(json.dumps({'layout_version':'butter-lemon-rotation-v2','files':['page.png'],'changes':{'baseline':False}}))
    monkeypatch.setattr(module,'OUTPUT',tmp_path)
    monkeypatch.setattr('app.services.delivery_shortlist.get_delivery_shortlist',lambda *a,**k:{'status':'READY','as_of':'2026-11-23','rows':[stock(1)],'counts':{},'sector_radar':[]})
    monkeypatch.setattr('app.services.telegram_alerts.get_or_create_market_pulse_policy',lambda db:SimpleNamespace(enabled=True))
    monkeypatch.setattr('app.services.telegram_alerts._eligible_recipients',lambda *a:[SimpleNamespace(recipient_id='test')])
    monkeypatch.setattr('app.services.telegram_alerts._deliver_event',lambda *a,**k:{'sent':0,'skipped':1,'failed':0})
    class DB:
        def __init__(self):self.calls=0
        def scalars(self,query):
            self.calls+=1
            return [] if self.calls==1 else ['SENT']
    result=module.prepare_and_deliver(DB(),datetime(2026,11,23,21,tzinfo=IST),token='test',send=True)
    assert result['status']=='DELIVERED' and result['sent']==0
    assert state.read_text()==original
