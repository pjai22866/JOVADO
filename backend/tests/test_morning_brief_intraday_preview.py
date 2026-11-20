from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
from app.services.morning_brief_intraday_preview import project_preview
NOW=datetime(2026,11,20,10,0,tzinfo=ZoneInfo('Asia/Kolkata'))

def inputs():
    stamp=NOW.isoformat()
    base={'as_of':date(2026,11,19),'indices':{'Nifty 50':{'price':100,'change_pct':3}},'cash_breadth':{'covered':10,'advances':9,'declines':1},'_liquid_symbols':['A'],'_delivery_rows':[{'symbol':'A','delivery_quantity_ratio':2}], 'futures':[]}
    live={'usable':True,'session_date':'2026-11-20','checked_at':stamp,'advances':6,'declines':4,'covered':10,'universe':12,'indices':[{'name':'Nifty 50','price':101,'change_pct':1,'status':'SNAPSHOT','as_of':stamp}], 'stocks':[{'symbol':'A','price':100,'change_pct':2,'vs_nifty_pp':1,'as_of':stamp,'above_vwap':True,'relative_volume':1.4}, {'symbol':'ILLIQ','price':100,'change_pct':20,'vs_nifty_pp':19,'as_of':stamp}], 'sectors':{'all':[{'index_name':'IT','change_pct':2,'relative_move_pct':1,'as_of':stamp}]}}
    options={'usable':True,'session_date':'2026-11-20','checked_at':stamp,'rows':[{'name':'Nifty 50','status':'SNAPSHOT','observed_at':stamp,'expiry':'2026-11-23','pcr':1.2}]}
    fno={'usable':True,'session_date':'2026-11-20','checked_at':stamp,'rows':[{'symbol':'A','classification_verified':True,'as_of':stamp,'group':'LONG_BUILDUP','oi_change_pct':4,'expiry':'2026-11-23'}]}
    return base,live,options,fno

def test_current_view_uses_today_and_keeps_rollover_and_dated_delivery():
    b,l,o,f=inputs();r=project_preview(b,l,o,f,NOW,opened=True)
    assert r['indices']['Nifty 50']['change_pct']==1
    assert r['strong_sectors'][0]['rs_vs_nifty']==1
    assert [x['symbol'] for x in r['stocks']]==['A']
    assert r['stocks'][0]['above_vwap'] is True
    assert r['stocks'][0]['relative_volume']==1.4
    assert r['futures'][0]['rollover_window'] is True
    assert 'rollover_window' not in f['rows'][0]
    assert r['double'][0]['delivery_quantity_ratio']==2
    assert r['options']['Nifty 50']['pcr']==1.2
    assert r['cash_breadth']['advances']==6

def test_stale_live_does_not_fall_back_to_previous_session():
    b,l,o,f=inputs();l['checked_at']=(NOW-timedelta(minutes=10)).isoformat()
    o['session_date']='2026-11-19';f['session_date']='2026-11-19'
    r=project_preview(b,l,o,f,NOW,opened=True)
    assert r['indices']=={} and r['stocks']==[] and r['options']=={} and r['futures']==[]
    assert r['mood']=='Waiting for live data'
    assert r['cash_breadth']=={}

def test_premarket_uses_daily_change_not_twenty_day_rs():
    b,l,o,f=inputs();b['indices']['IT']={'category':'Sector','price':110,'change_pct':5}
    b['_reference_futures']=[{'symbol':'A','group':'LONG_BUILDUP','oi_change_pct':4,'expiry':'2026-11-23'}]
    r=project_preview(b,{}, {}, {},NOW.replace(hour=8),opened=False,completed={'stocks':[{'symbol':'A','price':100,'change_pct':4}]})
    assert r['view_mode']=='PREMARKET'
    assert r['strong_sectors'][0]['rs_vs_nifty']==2 # 5% minus 3% = 2pp
    assert r['stocks'][0]['rs_vs_nifty']==1 # 4% minus 3% = 1pp
    assert r['futures'][0]['rollover_window'] is True
