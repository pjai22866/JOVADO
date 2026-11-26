from datetime import date,datetime
from types import SimpleNamespace
from app.services.monthly_seasonality_plan import due_plans,stored_plan
from app.services.seasonality_tracking import merge_month_plans


def test_early_is_ten_calendar_days_before_first_not_a_fixed_25th():
 assert due_plans(date(2026,11,20))==[]
 early=due_plans(date(2026,11,21))[0]
 assert early=={'target':date(2026,12,1),'phase':'early','due':date(2026,11,21)}
 assert due_plans(date(2026,11,24))[0]==early
 assert due_plans(date(2026,12,1))[0]=={'target':date(2026,12,1),'phase':'start','due':date(2026,12,1)}
 assert due_plans(date(2026,12,8))==[]
 assert due_plans(date(2026,12,22))[0]['target']==date(2027,1,1)
 assert due_plans(date(2028,2,20))[0]['due']==date(2028,2,20)


def test_phase_snapshots_are_independent_and_retry_does_not_rebuild(monkeypatch):
 import app.services.monthly_seasonality_plan as planner
 built=[]
 def build(db,target,as_of):
  built.append(as_of);return {'target':str(target),'as_of':str(as_of)}
 monkeypatch.setattr(planner,'build_plan',build)
 class DB:
  saved={}
  def scalar(self,query):
   p=query.compile().params;value=self.saved.get((p['report_kind_1'],p['market_date_1']))
   return SimpleNamespace(payload=value) if value else None
  def execute(self,query):
   p=query.compile().params;self.saved[(p['report_kind'],p['market_date'])]=p['payload']
  def commit(self):pass
 db=DB();target=date(2026,12,1)
 a=stored_plan(db,target,date(2026,11,23),phase='early')
 retry=stored_plan(db,target,date(2026,11,25),phase='early')
 b=stored_plan(db,target,date(2026,12,1),phase='start')
 assert retry==a and b['as_of']=='2026-12-01'
 assert a['report_phase']=='early' and b['report_phase']=='start' and len(built)==2


def test_tracking_union_keeps_early_members_and_first_bias():
 def plan(phase,day,entries):return {'target':'2026-12-01','as_of':day,'version':'test','report_phase':phase,'rows':[{'symbol':x['symbol']} for x in entries],'tracking_universe':entries}
 early=plan('early','2026-11-23',[{'symbol':'OLD','seasonal_side':'BULLISH'},{'symbol':'BOTH','seasonal_side':'BEARISH'}])
 start=plan('start','2026-12-01',[{'symbol':'NEW','seasonal_side':'BULLISH'},{'symbol':'BOTH','seasonal_side':'BULLISH'}])
 result=merge_month_plans([start,early]);rows={x['symbol']:x for x in result['tracking_universe']}
 assert set(rows)=={'OLD','BOTH','NEW'}
 assert rows['BOTH']['seasonal_side']=='BEARISH' and rows['BOTH']['updated_seasonal_side']=='BULLISH'
 assert rows['NEW']['selection_as_of']=='2026-12-01' and rows['OLD']['selection_as_of']=='2026-11-23'
 assert result['report_phase']=='early+start'


def test_dispatch_first_day_uses_current_month_and_phase_caption(monkeypatch):
 import app.services.telegram_alerts as alerts
 import app.services.market_data_freshness as freshness
 import app.services.monthly_seasonality_plan as plans
 import app.services.planner_media as media
 import app.services.seasonality_tracking as tracking
 from app.services.market_data_freshness import INDIA_TIME
 monkeypatch.setattr(alerts,'get_or_create_seasonality_policy',lambda db:SimpleNamespace(enabled=True,monthly_plan_enabled=True))
 monkeypatch.setattr(freshness,'latest_completed_market_date',lambda now:(date(2026,12,1),None))
 monkeypatch.setattr(tracking,'dispatch_tracking',lambda *a:{'status':'READY'})
 seen=[]
 monkeypatch.setattr(plans,'stored_plan',lambda db,target,as_of,phase: {'target':str(target),'as_of':str(as_of),'counts':{'eligible':1}})
 monkeypatch.setattr(media,'deliver_planner',lambda *a,**k:seen.append(k) or {'status':'READY'})
 alerts.dispatch_seasonality_monthly_plan(None,'unused',date(2026,12,1),now=datetime(2026,12,1,21,20,tzinfo=INDIA_TIME))
 assert len(seen)==1 and 'phase:start:2026-12' in seen[0]['key']
 assert 'December 2026' in seen[0]['subtitle'] and 'Month-start Updated' in seen[0]['subtitle']
 assert not seen[0]['send_pdf']


def test_saturday_early_watch_uses_friday_close_and_waits_until_send_time(monkeypatch):
 import app.services.telegram_alerts as alerts
 import app.services.market_data_freshness as freshness
 import app.services.monthly_seasonality_plan as plans
 import app.services.planner_media as media
 import app.services.seasonality_tracking as tracking
 from app.services.market_data_freshness import INDIA_TIME
 monkeypatch.setattr(alerts,'get_or_create_seasonality_policy',lambda db:SimpleNamespace(enabled=True,monthly_plan_enabled=True))
 monkeypatch.setattr(freshness,'latest_completed_market_date',lambda now:(date(2026,11,20),None))
 monkeypatch.setattr(tracking,'dispatch_tracking',lambda *a:{'status':'READY'})
 seen=[]
 monkeypatch.setattr(plans,'stored_plan',lambda db,target,as_of,phase:{'as_of':str(as_of),'counts':{'eligible':1}})
 monkeypatch.setattr(media,'deliver_planner',lambda *a,**k:seen.append(k) or {'status':'READY'})
 alerts.dispatch_seasonality_monthly_plan(None,'unused',date(2026,11,20),now=datetime(2026,11,21,19,0,tzinfo=INDIA_TIME))
 assert seen==[]
 alerts.dispatch_seasonality_monthly_plan(None,'unused',date(2026,11,20),now=datetime(2026,11,21,21,20,tzinfo=INDIA_TIME))
 assert 'phase:early:2026-12' in seen[0]['key'] and 'Early Watch' in seen[0]['subtitle']
 assert '20-11-26' in seen[0]['subtitle']


def test_alerts_control_center_displays_the_new_weekend_phase_schedule():
 from app.services.telegram_control_center import next_check,WORKFLOWS
 from app.services.market_data_freshness import INDIA_TIME
 now=datetime(2026,11,21,20,0,tzinfo=INDIA_TIME)
 assert next_check('seasonality',now)=='2026-11-21T21:20:00+05:30'
 assert next_check('seasonality',now.replace(hour=21,minute=30))=='2026-11-21T21:45:00+05:30'
 record=next(r for r in WORKFLOWS if r[0]=='seasonality')
 assert record[2]=='seasonality-plan' and '10 calendar days' in record[5]
