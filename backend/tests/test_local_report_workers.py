from datetime import date,datetime
from types import SimpleNamespace
import pytest
from app.services.market_data_freshness import INDIA_TIME
from app.services.gcd_monthly_performance import due_month,recover_rows,outcome_row
from app.services.daily_closing_auto import session_gate,approved_renderer
from app.services import local_reports

def at(day,h=21,m=15):return datetime.fromisoformat(day).replace(hour=h,minute=m,tzinfo=INDIA_TIME)

def test_month_end_gate_and_catchup():
    assert due_month(at('2026-11-30'))==date(2026,11,1)
    assert due_month(at('2026-11-30',21,14)) is None
    assert due_month(at('2026-12-01'))==date(2026,11,1)
    assert due_month(at('2026-11-22')) is None

def test_delivered_cycle_recipient_family_dedup_and_legacy_gap():
    candidate={'symbol':'TEST','cycle':{'cycle_id':'cycle','anchor_date':'2026-11-20','direction':'BEARISH'}}
    deliveries=[{'event_key':'gcd-digest-album:2026-11-18','category':'GCD_DIGEST_ALBUM','status':'SENT'}]*2
    deliveries+=[{'event_key':'legacy','category':'GCD_UPCOMING','status':'SENT','message_preview':'• TEST'}]
    snapshots={'gcd-digest-preview:2026-11-18':{'lists':{'quick':[candidate],'focus':[candidate]}}}
    rows,missing=recover_rows(deliveries,snapshots)
    assert len(rows)==1 and len(rows[0]['families'])==2 and len(missing)==1
    rows,_=recover_rows([{**deliveries[0],'status':'FAILED'}],snapshots);assert not rows

def test_bearish_return_raw_and_direction_are_separate():
    row={'direction':'BEARISH'};outcome={'entry_date':date(2026,11,18),'exit_date':date(2026,11,20),'entry_close':100,'exit_close':90}
    result=outcome_row(row,outcome,date(2026,11,30))
    assert result['status']=='Completed' and result['raw_return_pct']==-10 and result['directed_return_pct']==10
    assert result['stock_price_result']=='Negative'
    assert outcome_row(row,outcome,date(2026,11,19))['status']=='In progress'
    assert outcome_row(row,{**outcome,'entry_close':None},date(2026,11,30))['status']=='Pending'

def test_closing_never_uses_sunday_previous_close_as_today():
    assert session_gate(at('2026-11-22'))=='NO_TRADING_SESSION'
    assert session_gate(at('2026-11-20',20,44))=='BEFORE_SCHEDULE'
    assert session_gate(at('2026-11-20',20,45))=='READY'

def test_download_paths_are_confined(tmp_path,monkeypatch):
    monkeypatch.setattr(local_reports,'ROOT',tmp_path)
    folder=tmp_path/'daily-closing';folder.mkdir();(folder/'report.pdf').write_bytes(b'%PDF')
    assert local_reports.report_file('daily-closing','report.pdf')==folder/'report.pdf'
    with pytest.raises(ValueError):local_reports.report_file('daily-closing','../.env')
    with pytest.raises(ValueError):local_reports.report_file('bad','report.pdf')
    (folder/'secret.pdf').symlink_to(tmp_path/'outside.pdf');(tmp_path/'outside.pdf').write_bytes(b'private')
    with pytest.raises(FileNotFoundError):local_reports.report_file('daily-closing','secret.pdf')

def test_closing_renderer_handles_all_positive_watch_candidates_without_overflow(tmp_path):
    import json,subprocess,sys
    from pathlib import Path
    from pypdf import PdfReader
    from app.services.daily_closing_auto import RENDERER
    stock=lambda i:dict(symbol=f'STOCK{i}',pct=60,dq=2,vol=3,price=1)
    data=dict(session='2026-11-20',home={'indices':[('Nifty 50',100,1),('Nifty Bank',200,-1)],'sectors':[('Bank',1,0)]},candles={'Nifty 50':{'open':99,'low':98,'high':101,'close':100}},tiles=[('Index','100','+1%','#27D3A7')]*6,day_read='Verified completed session',breadth_note='Cash breadth',flows=[('FII','+100 cr','#27D3A7')],flow_note='Dated',five_dates='Five dated sessions',feed_note='2026-11-20',five_labels=['Mon','Tue','Wed','Thu','Fri'],verification_note='Verified',delivery=[stock(i) for i in range(7)],volume=[stock(i) for i in range(6)],trends=[dict(symbol='TREND',p2=50,p1=55,pct=60,price=1)],trend_header='Three sessions',fno_groups={},fno_verified=True,ban=[('Ban','None')],bulk_extremes=[('Buy','Pending')],levels=['Pending']*5,next_session='23 Nov 2026',option_rows={'CE':[],'PE':[]},option_expiry='Pending',option_note='Pending',coverage_note='Dated verified feeds, pending items explicit.')
    source=tmp_path/'source.json';source.write_text(json.dumps(data));target=tmp_path/'report.pdf'
    subprocess.run([sys.executable,str(RENDERER),str(source),str(target)],check=True,capture_output=True,text=True)
    reader=PdfReader(target);assert len(reader.pages)==3
    texts=[p.extract_text() for p in reader.pages]
    assert all('20 Nov 2026' in text for text in texts)
    assert all(f'STOCK{i}' in texts[1] for i in range(7))
    assert 'Nifty call OI' in texts[2] and 'Sector vs FII' in texts[2]
