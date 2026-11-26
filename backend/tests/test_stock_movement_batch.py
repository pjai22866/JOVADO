from datetime import datetime,timedelta
from io import BytesIO
from types import SimpleNamespace
from PIL import Image
from app.services.market_data_freshness import INDIA_TIME
from app.services.stock_movement_batch import select_movements,event_key,render_batch,page_layout,cell_values,deliver_pending_batch

NOW=datetime(2026,11,25,10,2,tzinfo=INDIA_TIME)
CANDLE=NOW.replace(minute=0).isoformat()
SCOPE='stock-price-action:2026-11-25'

def row(i=0,**extra):return {'symbol':f'STOCK{i}','event':'watch:high','status':'Watchlist Break','bar_move':1.25,'level':123.45,'rvol':2.3,'from_watch':True,'fno':i%2==0,**extra}
def batch(n):return {'version':1,'scope':SCOPE,'candle':CANDLE,'observed_at':NOW.timestamp(),'rows':[row(i) for i in range(n)]}


def test_all_eligible_events_are_kept_with_cooldown_and_no_top_three_cap():
 rows=[row(i) for i in range(13)]
 selected,blocked=select_movements(rows,{},NOW.timestamp(),2700,SCOPE,CANDLE)
 assert selected==rows and blocked==[]
 last={'STOCK0':{'kind':'watch:high','at':NOW.timestamp()-2699},'STOCK1':{'kind':'watch:high','at':NOW.timestamp()-2700},'STOCK2':{'kind':'watch:low','at':NOW.timestamp()-1}}
 selected,_=select_movements(rows,last,NOW.timestamp(),2700,SCOPE,CANDLE)
 assert 'STOCK0' not in [r['symbol'] for r in selected]
 assert {'STOCK1','STOCK2'}<=set(r['symbol'] for r in selected)


def test_legacy_sent_and_uncertain_events_are_never_rebroadcast_in_new_batch():
 rows=[row(i) for i in range(5)]
 legacy={event_key(SCOPE,CANDLE,rows[0]):{'SENT'},event_key(SCOPE,CANDLE,rows[1]):{'UNKNOWN'},event_key(SCOPE,CANDLE,rows[2]):{'SENDING'},event_key(SCOPE,CANDLE,rows[3]):{'FAILED'}}
 selected,blocked=select_movements(rows,{},NOW.timestamp(),2700,SCOPE,CANDLE,legacy)
 assert [r['symbol'] for r in selected]==['STOCK3','STOCK4'] and len(blocked)==3


def test_single_card_is_small_and_all_stocks_and_fields_paginate_losslessly():
 single=Image.open(BytesIO(render_batch(batch(1))[0]))
 assert single.width==1500 and single.height<700
 data=batch(19);layout=page_layout(data)
 assert [r['symbol'] for page in layout for r,_,_ in page]==[r['symbol'] for r in data['rows']]
 assert [len(p) for p in layout]==[8,8,3]
 assert len(render_batch(batch(8)))==1 and len(render_batch(data))==3
 values=' '.join(cell_values(row(),NOW))
 for item in ('STOCK0','F&O','Watchlist Break','+1.25%','Rs 123.45','2.30x','10:02 IST','2-session watchlist'):assert item in values
 missing=' '.join(cell_values(row(level=None,rvol=None,from_watch=False,fno=False),NOW))
 assert missing.count('Not supplied')==2 and 'F&O' not in missing


def test_failed_batch_retries_frozen_candle_and_preserves_checkpoints(monkeypatch):
 import app.services.telegram_intraday_monitor as monitor
 import app.services.telegram_alerts as alerts
 import app.services.stock_movement_batch as module
 monkeypatch.setattr(monitor,'save_state',lambda *a:None)
 monkeypatch.setattr(module,'ledger_states',lambda *a:{})
 monkeypatch.setattr(module,'render_batch',lambda b:(b'image',))
 calls=[]
 def deliver(*a,**kw):
  calls.append(kw);return {'failed':1 if len(calls)==1 else 0,'sent':0 if len(calls)==1 else 1,'skipped':0}
 monkeypatch.setattr(alerts,'_deliver_event',deliver)
 state={'pending_movement_batch':batch(12)}
 assert not deliver_pending_batch(None,'unused',None,state,SCOPE,NOW)
 assert 'checked_bar' not in state and 'last_event' not in state
 assert deliver_pending_batch(None,'unused',None,state,SCOPE,NOW+timedelta(minutes=20))
 assert calls[0]['event_key']==calls[1]['event_key']
 assert len(state['last_event'])==12 and state['checked_bar']==CANDLE
 assert 'pending_movement_batch' not in state


def test_album_limit_and_resume_do_not_resend_confirmed_parts(monkeypatch):
 import app.services.telegram_intraday_monitor as monitor
 import app.services.telegram_alerts as alerts
 import app.services.stock_movement_batch as module
 monkeypatch.setattr(monitor,'save_state',lambda *a:None)
 monkeypatch.setattr(module,'ledger_states',lambda *a:{})
 monkeypatch.setattr(module,'render_batch',lambda b:tuple(b'page' for _ in range(11)))
 calls=[]
 def deliver(*a,**kw):
  calls.append(kw)
  return {'failed':1 if len(calls)==2 else 0,'sent':0 if len(calls)==2 else 1,'skipped':0}
 monkeypatch.setattr(alerts,'_deliver_event',deliver)
 state={'pending_movement_batch':batch(85)}
 assert not deliver_pending_batch(None,'unused',None,state,SCOPE,NOW)
 assert len(calls[0]['album'])==10 and 'photo' in calls[1]
 assert state['pending_movement_batch']['next_part']==1
 assert deliver_pending_batch(None,'unused',None,state,SCOPE,NOW)
 assert calls[1]['event_key']==calls[2]['event_key']!=calls[0]['event_key']
 assert len(state['last_event'])==85


def test_uncertain_batch_blocks_resend_and_does_not_advance_cooldown(monkeypatch):
 import app.services.telegram_intraday_monitor as monitor
 import app.services.telegram_alerts as alerts
 import app.services.stock_movement_batch as module
 monkeypatch.setattr(monitor,'save_state',lambda *a:None)
 monkeypatch.setattr(module,'render_batch',lambda b:(b'image',))
 monkeypatch.setattr(module,'ledger_states',lambda db,keys:{keys[0]:{'UNKNOWN'}})
 monkeypatch.setattr(alerts,'_deliver_event',lambda *a,**k:(_ for _ in ()).throw(AssertionError('Must not resend uncertain media')))
 state={'pending_movement_batch':batch(3)}
 assert not deliver_pending_batch(None,'unused',None,state,SCOPE,NOW)
 assert state['movement_batch_issue']=='DELIVERY_REVIEW' and 'checked_bar' not in state


def test_worker_sends_one_batch_for_twelve_new_stocks(monkeypatch):
 import app.services.stock_price_action_alert as worker
 import app.services.stock_movement_batch as module
 import app.services.telegram_intraday_monitor as monitor
 import app.services.telegram_alerts as alerts
 opened=NOW.replace(hour=9,minute=15)
 session=SimpleNamespace(opens_at=opened,closes_at=opened+timedelta(hours=6,minutes=15),trading_date=opened.date())
 state={'daily':{'universe':{'x':1}}};calls=[]
 monkeypatch.setattr(monitor,'load_state',lambda *a:state)
 monkeypatch.setattr(monitor,'save_state',lambda *a:None)
 monkeypatch.setattr(worker,'due_digest',lambda *a:None)
 monkeypatch.setattr(worker,'_report',lambda *a:{'events':[row(i) for i in range(12)]})
 monkeypatch.setattr(worker,'_fno_flags',lambda *a:{})
 monkeypatch.setattr(module,'ledger_states',lambda *a:{})
 monkeypatch.setattr(module,'freeze_batch',lambda db,scope,candle,rows,flags,now:{'version':1,'scope':scope,'candle':candle,'rows':rows})
 monkeypatch.setattr(alerts,'_deliver_event',lambda *a,**k:calls.append(k) or {'sent':1,'skipped':0,'failed':0})
 worker.run_stock_price_action(None,'unused',SimpleNamespace(personal_enabled=True),{},[1],session,NOW)
 assert len(calls)==1 and len(calls[0]['album'])==2
 assert calls[0]['category']=='STOCK_PRICE_ACTION_MOVE'
 assert len(state['last_event'])==12 and state['checked_bar']==CANDLE


def test_first_writer_freezes_the_list_even_if_later_capture_changes(monkeypatch):
 import copy,json
 import app.services.telegram_intraday_monitor as monitor
 from app.services.stock_movement_batch import freeze_batch
 class DB:
  def __init__(self):self.saved={}
  def execute(self,query,params):self.saved.setdefault(params['scope'],json.loads(params['payload']))
  def commit(self):pass
 db=DB()
 monkeypatch.setattr(monitor,'load_state',lambda db,scope:copy.deepcopy(db.saved[scope]))
 first=freeze_batch(db,SCOPE,CANDLE,[row(1),row(2)],{'STOCK1':True},NOW)
 retry=freeze_batch(db,SCOPE,CANDLE,[row(99)],{},NOW+timedelta(minutes=1))
 assert retry==first and [r['symbol'] for r in retry['rows']]==['STOCK1','STOCK2']
 assert retry['rows'][0]['fno'] and not retry['rows'][1]['fno']
