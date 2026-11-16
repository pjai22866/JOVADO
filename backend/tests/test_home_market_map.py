from copy import deepcopy
from datetime import datetime
from io import BytesIO
from unittest.mock import Mock

from PIL import Image

from app.services import home_market_map as market_map
from app.services.home_market_map_image import render_market_map
from app.services.home_radar import FILTERS, opportunity_radar


def at(hour, minute, day=16):
    return datetime(2026,11,day,hour,minute,tzinfo=market_map.IST)


def data(slot, nifty=.3):
    return {
        'slot':slot,'session_date':'2026-11-16','as_of':at(13,45).isoformat(),
        'observed_at':at(13,45).isoformat(),'previous_session':'2026-11-13',
        'indices':[{'name':'Nifty 50','change_pct':nifty},
                   {'name':'Nifty IT','category':'Sector','change_pct':nifty+.4}],
        'stocks':[{'symbol':'TEST','change_pct':1.0}],
        'futures':[],'index_futures':[],'breadth':{},
    }


def test_exact_live_slots_and_closing_retry_window():
    assert market_map.due_slot(at(11,44)) is None
    assert market_map.due_slot(at(11,45))=='1145'
    assert market_map.due_slot(at(11,47))=='1145'
    assert market_map.due_slot(at(11,48)) is None
    assert market_map.due_slot(at(13,45))=='1345'
    assert market_map.due_slot(at(15,39)) is None
    assert market_map.due_slot(at(15,40))=='close'
    assert market_map.due_slot(at(20,20))=='close'
    assert market_map.due_slot(at(21,31)) is None
    assert market_map.due_slot(at(11,45,day=14)) is None


def test_radar_uses_home_filters_and_liquidity_gate():
    common={'turnover_proxy':10_000_000,'previous_close':100,'day_high':110,'day_low':90}
    stocks=[{**common,'symbol':'UP','price':109.5,'change_pct':9.5,'day_open':103,'relative_volume':2.1},
            {**common,'symbol':'DOWN','price':90.3,'change_pct':-9.7,'day_open':97},
            {**common,'symbol':'EXCLUDED','price':109.8,'change_pct':9.8,'turnover_proxy':1}]
    radar=opportunity_radar(stocks)
    assert tuple(radar)==FILTERS
    expected=('UP','DOWN','UP','DOWN','UP','DOWN','UP')
    assert [v['rows'][0]['symbol'] for v in radar.values()]==list(expected)
    assert {v['count'] for v in radar.values()}=={1}


def test_delivery_freezes_payload_and_compares_with_sent_map(monkeypatch):
    stores={'home-market-map:2026-11-16:1145':{'delivered':True,'data':data('1145',.1)}}
    monkeypatch.setattr(market_map,'load_state',lambda db,key:deepcopy(stores.get(key,{})))
    monkeypatch.setattr(market_map,'save_state',lambda db,key,value:stores.update({key:deepcopy(value)}))
    monkeypatch.setattr(market_map,'get_or_create_market_pulse_policy',lambda db:Mock(enabled=True))
    build=Mock(return_value=data('1345'))
    monkeypatch.setattr(market_map,'build_map',build)
    send=Mock(side_effect=[{'sent':1,'failed':1,'skipped':0},{'sent':1,'failed':0,'skipped':1}])
    monkeypatch.setattr(market_map,'_deliver_event',send)
    assert market_map.run(None,at(13,45),send=True,token='test')['status']=='PROCESSED'
    assert market_map.run(None,at(13,46),send=True,token='test')['status']=='PROCESSED'
    assert market_map.run(None,at(13,47),send=True,token='test')['status']=='ALREADY_SENT'
    build.assert_called_once()
    assert send.call_args_list[0].kwargs==send.call_args_list[1].kwargs
    assert abs(stores['home-market-map:2026-11-16:1345']['data']['comparison']['nifty_pp']-.2)<1e-9
    with Image.open(BytesIO(send.call_args.kwargs['photo'])) as image:
        assert image.size==(1500,1620)


def test_previous_session_cash_snapshot_never_delivers_as_current_closing_map(monkeypatch):
    stale={'closing':{'session_date':'2026-11-13','fresh':True,'usable':True}}
    monkeypatch.setattr(market_map,'home_api',lambda resource:stale)
    assert market_map.build_map(None,at(15,40),'close') is None


def test_map_renders_missing_futures_and_holdover_comparison():
    report=data('close')
    report['comparison']=market_map.compare_map(report,data('1345',.5))
    with Image.open(BytesIO(render_market_map(report))) as image:
        assert image.size==(1500,1620)
