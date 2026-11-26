from io import BytesIO
from PIL import Image
from app.services.research_alert_image import alert_layout,display_text,render_alert,frozen_alert


def test_all_text_fields_survive_wrapping_and_multi_page_alerts():
 message='TradON • Active\nTEST — Bullish cycle active\n\nCycle evidence\n• 6 years · 83.3% win\n• Validation: 🟢 Validated · 2 years · 100.0%\n\n'+('\n'.join(f'Field {i} value 123.45× unchanged' for i in range(90)))
 layouts,_,_=alert_layout(message,'gcd')
 rendered=''.join(text for page in layouts for _,_,lines in page for text,_ in lines)
 assert ''.join(rendered.split())==''.join(display_text(message).split())
 pages=render_alert(message,'GCD Active Priority','Dated fixture',theme='gcd')
 assert len(pages)>1 and all(Image.open(BytesIO(b)).size==(1500,1620) for b in pages)


def test_stock_palette_and_full_movement_evidence():
 message='TradON · Stock Radar Alert\nTEST · F&O · Breakout\nClosed candle 09:30 IST · 15m +2.10% · Level ₹123.45 · RVOL 2.30× · From 2-session watchlist'
 pages=render_alert(message,'Stock Radar · Movement Alert','Dated fixture',theme='stock')
 assert len(pages)==1
 assert Image.open(BytesIO(pages[0])).getpixel((0,0))==(248,243,234)


def test_retry_freezes_source_and_does_not_replace_it(monkeypatch):
 import app.services.telegram_intraday_monitor as monitor
 saved={}
 monkeypatch.setattr(monitor,'load_state',lambda db,key:saved.get(key,{}))
 monkeypatch.setattr(monitor,'save_state',lambda db,key,value:saved.setdefault(key,value))
 original,pages=frozen_alert(None,'same-event','Original 83.3%','GCD Active Priority','20 Nov',theme='gcd')
 retry,retry_pages=frozen_alert(None,'same-event','Changed 99%','Different','21 Nov',theme='stock')
 assert retry==original and retry_pages==pages
 assert original['message']=='Original 83.3%'


def test_active_priority_dispatch_keeps_original_dedup_key_and_uses_media(monkeypatch):
 from datetime import date
 from types import SimpleNamespace
 import app.services.telegram_alerts as alerts
 import app.services.research_alert_image as images
 candidate={'symbol':'TEST','stage':'READY_FOR_REVIEW','cycle':{'direction':'bullish','state':'ACTIVE','sample_years':8,'win_rate_pct':87.5,'cycle_id':'ID','anchor_date':'2026-11-01'},'validation':{'status':'VALIDATED'},'seasonality':{'status':'ALIGNED'},'technical':{'daily':{'cycle_alignment':'ALIGNED'},'weekly':{'cycle_alignment':'ALIGNED'}},'market_regime':{'overall':'SUPPORTIVE'},'participation':{'obv':{'trend':'RISING'},'volume':{'vs_own_20d':1.2},'delivery':{'trend':'RISING'},'reaction':{'label':'ACCUMULATION'}}}
 policy=SimpleNamespace(enabled=True,monthly_plan_enabled=False,upcoming_enabled=False,focus_enabled=False,active_priority_enabled=True)
 class DB:
  def get(self,*a):return policy
 monkeypatch.setattr(alerts,'_candidate_rows',lambda *a:[candidate])
 def frozen(db,key,message,title,subtitle,theme):return {'message':message,'subtitle':subtitle},(b'fake-image',)
 monkeypatch.setattr(images,'frozen_alert',frozen)
 calls=[]
 monkeypatch.setattr(alerts,'_deliver_event',lambda *a,**kw:calls.append(kw) or {'sent':1,'skipped':0,'failed':0})
 alerts.dispatch_gcd_cycle_alerts(DB(),'unused',date(2026,11,20))
 assert len(calls)==1 and calls[0]['photo']==b'fake-image'
 assert calls[0]['event_key']=='gcd-active:TEST:ID:2026-11-01'
 assert calls[0]['category']=='GCD_ACTIVE_PRIORITY' and 'TEST' in calls[0]['message']
