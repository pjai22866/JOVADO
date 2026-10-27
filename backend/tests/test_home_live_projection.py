from datetime import datetime, timedelta, timezone

from app.services.home_live_projection import project_quotes, select_members
from app.services import home_breadth as service

NOW=datetime(2026,10,26,5,tzinfo=timezone.utc)


def quote(price=100,change=1,stamp=NOW,**extra):
    return {'last_price':price,'net_change':change,'last_trade_time':stamp.isoformat(),**extra}


def inputs():
    stocks=[{'symbol':'AAA','upstox_instrument_key':'eqA','sector':'Auto','industry':'Cars'},
        {'symbol':'BBB','upstox_instrument_key':'eqB','sector':'Auto','industry':'Cars'},
        {'symbol':'OLD','upstox_instrument_key':'old'}]
    indices=[{'index_name':'Nifty 50','category':'Broad','upstox_instrument_key':'nifty'},
        {'index_name':'Nifty Auto','category':'Sector','upstox_instrument_key':'auto'},
        {'index_name':'Nifty IT','category':'Sector','upstox_instrument_key':'it'}]
    membership=[{'index_name':'Nifty Auto','symbol':s} for s in ('AAA','BBB','MISSING')]
    quotes={'eqA':quote(110,10,volume=1000,average_price=108),
        'eqB':quote(90,-10,volume=2000,average_price=95),
        'old':quote(stamp=NOW-timedelta(days=3)),
        'nifty':quote(101,1),'auto':quote(103,3),'it':quote(99,-1)}
    return stocks,indices,membership,quotes


def project():
    return project_quotes(*inputs(),NOW)


def test_current_quotes_not_old_stocks_feed_heatmap_and_peer_comparisons():
    result=project()
    assert set(result['stock_map'])=={'AAA','BBB'}
    stock=result['stock_map']['AAA']
    assert stock['change_pct']==10 and stock['close']==110
    assert stock['vs_nifty_pp']==9 and stock['vs_sector_pp']==7
    assert stock['above_vwap'] is True
    assert stock['sector_index']=='Nifty Auto'
    # Explicit estimate uses today's cumulative volume, not EOD turnover.
    assert result['heatmap'][0]['symbol']=='BBB'
    assert result['heatmap'][0]['turnover_proxy']==180000


def test_sectors_use_today_relative_moves_and_exact_stored_members():
    sectors=project()['sectors']
    assert sectors['leaders'][0]['index_name']=='Nifty Auto'
    assert sectors['leaders'][0]['relative_move_pct']==2
    assert sectors['laggards'][0]['index_name']=='Nifty IT'
    assert sectors['laggards'][0]['relative_move_pct']==-2
    auto=sectors['leaders'][0]
    assert auto['member_covered']==2 and auto['member_total']==3
    assert auto['leaders'][0]['symbol']=='AAA'
    assert auto['draggers'][0]['symbol']=='BBB'


def test_missing_stale_future_or_misaligned_benchmark_withholds_relative_values():
    stocks,indices,membership,quotes=inputs()
    for stamp in (NOW-timedelta(days=3),NOW+timedelta(seconds=1),NOW-timedelta(minutes=6)):
        quotes['nifty']=quote(stamp=stamp)
        result=project_quotes(stocks,indices,membership,quotes,NOW)
        assert result['sectors']['all']==[]
        assert result['stock_map']['AAA']['vs_nifty_pp'] is None
        assert result['indices'][0]['price'] is None
    quotes['nifty']=quote(stamp=NOW-timedelta(seconds=121))
    result=project_quotes(stocks,indices,membership,quotes,NOW)
    assert result['sectors']['all']==[]
    assert result['stock_map']['AAA']['vs_nifty_pp'] is None


def test_ambiguous_sector_membership_is_not_resolved_by_best_return():
    stocks,indices,membership,quotes=inputs()
    membership.append({'index_name':'Nifty IT','symbol':'AAA'})
    row=project_quotes(stocks,indices,membership,quotes,NOW)['stock_map']['AAA']
    assert row['sector_index'] is None and row['vs_sector_pp'] is None
    assert row['sector_indices']==['Nifty Auto','Nifty IT']


def test_live_members_partial_coverage_and_no_completed_quote_fallback():
    result={'usable':True,'as_of':NOW.isoformat(),**project()}
    membership=inputs()[2]
    members=select_members(result,'Nifty Auto',membership)
    assert members['covered']==2 and members['constituent_count']==3
    assert members['stocks'][0]['symbol']=='AAA'
    assert select_members({**result,'usable':False},'Nifty Auto',membership)['stocks']==[]
    assert not select_members(result,'Unknown index',membership)['usable']


def test_missing_volume_does_not_make_up_liquidity_or_drop_valid_price():
    stocks,indices,membership,quotes=inputs()
    quotes['eqA'].pop('volume')
    result=project_quotes(stocks,indices,membership,quotes,NOW)
    assert result['stock_map']['AAA']['turnover_proxy'] is None
    assert [r['symbol'] for r in result['heatmap']]==['BBB']


def test_sector_and_index_member_ranks_exclude_time_misaligned_quotes():
    stocks,indices,membership,quotes=inputs()
    quotes['eqB']=quote(90,-10,stamp=NOW-timedelta(seconds=121),volume=2000)
    result=project_quotes(stocks,indices,membership,quotes,NOW)
    # The valid stock quote remains available as its own dated snapshot,
    # while a current sector comparison excludes it from the member rank.
    assert 'BBB' in result['stock_map']
    auto=result['sectors']['leaders'][0]
    assert auto['member_covered']==1 and auto['member_total']==3
    assert [r['symbol'] for r in auto['leaders']]==['AAA']
    members=select_members({'usable':True,**result},'Nifty Auto',membership)
    assert members['covered']==1
    assert [r['symbol'] for r in members['stocks']]==['AAA']


def test_members_cannot_look_current_when_the_index_quote_is_missing():
    result=project()
    result['indices'][1].update(status='UNAVAILABLE',price=None,as_of=None)
    members=select_members({'usable':True,**result},'Nifty Auto',inputs()[2])
    assert not members['usable'] and members['stocks']==[]


def test_actual_history_only_after_collection_and_resets_by_session(monkeypatch):
    base={'usable':True,'session_date':'2026-10-26','covered':3,'universe':5,
        'advances':2,'declines':1,'unchanged':0,'checked_at':NOW.isoformat(),'as_of':NOW.isoformat()}
    monkeypatch.setattr(service,'_collect',lambda:dict(base))
    monkeypatch.setattr(service,'_history',[])
    monkeypatch.setattr(service,'_value',None)
    monkeypatch.setattr(service,'_updated',0)
    monkeypatch.setattr(service,'_failure',None)
    monkeypatch.setattr(service,'_busy',False)
    service._refresh()
    assert len(service._history)==1
    assert service._history[0]['as_of']==NOW.isoformat()
    assert service._history[0]['advancing_share']==66.667
    base.update(session_date='2026-10-27',checked_at='2026-10-27T05:00:00Z')
    service._refresh()
    assert len(service._history)==1 and service._history[0]['session_date']=='2026-10-27'


def test_closed_snapshot_has_no_current_arrays_or_old_history(monkeypatch):
    monkeypatch.setattr(service,'session_state',lambda now:('2026-10-26',False,None))
    monkeypatch.setattr(service,'_value',{'usable':True,'session_date':'2026-10-23','covered':5})
    monkeypatch.setattr(service,'_history',[{'session_date':'2026-10-23'}])
    monkeypatch.setattr(service,'_updated',1000)
    monkeypatch.setattr(service,'monotonic',lambda:1001)
    result=service.breadth_snapshot()
    assert result['status']=='CLOSED' and not result['usable']
    for key in ('stocks','indices','heatmap','history'):
        assert result[key]==[]
    assert result['sectors']['all']==[]


def test_index_quotes_survive_a_missing_stock_batch_without_invented_breadth(monkeypatch):
    stocks,indices,membership,quotes=inputs()
    quotes={key:row for key,row in quotes.items() if key in {'nifty','auto','it'}}
    value={'usable':True,'session_date':'2026-10-26','covered':0,'universe':3,'universe_date':'2026-10-23',
        '_projection_input':{'stocks':stocks,'indices':indices,'membership':membership,'quotes':quotes}}
    monkeypatch.setattr(service,'_value',value)
    monkeypatch.setattr(service,'_updated',1000)
    monkeypatch.setattr(service,'_busy',True)
    monkeypatch.setattr(service,'_failure',None)
    monkeypatch.setattr(service,'_history',[])
    monkeypatch.setattr(service,'session_state',lambda now:('2026-10-26',True,None))
    monkeypatch.setattr(service,'monotonic',lambda:1001)
    class Clock:
        @staticmethod
        def now(zone): return NOW
    monkeypatch.setattr(service,'datetime',Clock)
    result=service.breadth_snapshot()
    assert result['usable'] and result['status']=='PARTIAL'
    assert result['covered']==0 and result['stocks']==[] and result['history']==[]
    assert result['indices'][0]['price']==101
    assert '_projection_input' not in result
