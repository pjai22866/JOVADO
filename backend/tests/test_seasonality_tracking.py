from datetime import date
import pytest
from types import SimpleNamespace
from io import BytesIO
from PIL import Image
from app.services.seasonality_tracking import movement,tracking_dates,snapshot,render_tracking,dispatch_tracking


def test_bearish_fall_is_favorable_but_not_a_trade_profit():
 assert movement(100,80,'BEARISH')['direction_return_pct']==pytest.approx(20)
 assert movement(100,80,'BEARISH')['outcome']=='FAVORABLE'
 assert movement(100,80,'BULLISH')['outcome']=='UNFAVORABLE'
 assert movement(100,100,'BEARISH')['outcome']=='FLAT'
 assert movement(None,80,'BEARISH')['status']=='PENDING'


def test_tracking_starts_in_target_month_and_weekly_final_dates_are_explicit():
 target=date(2026,11,1)
 assert tracking_dates(target,date(2026,10,30)) is None
 weekly=tracking_dates(target,date(2026,11,20))
 assert weekly['baseline_date']==date(2026,10,30)
 assert weekly['weekly'] and not weekly['final']
 assert not tracking_dates(target,date(2026,11,23))['weekly']
 final=tracking_dates(target,date(2026,12,2))
 assert final['as_of']==date(2026,11,30) and final['final']


def test_snapshot_tracks_frozen_members_and_requires_exact_dates():
 class DB:
  def execute(self,*a):
   return SimpleNamespace(mappings=lambda:[{'symbol':'FIXED','date':date(2026,10,30),'close':100,'series':'EQ'},{'symbol':'FIXED','date':date(2026,11,19),'close':120,'series':'EQ'}])
 report={'target':'2026-11-01','as_of':'2026-10-26','version':'test','tracking_universe':[{'symbol':'FIXED','seasonal_side':'BULLISH','selection':'FOCUS'}],'rows':[{'symbol':'NEW_HINDSIGHT_STOCK'}]}
 result=snapshot(DB(),report,date(2026,11,20))
 assert [r['symbol'] for r in result['rows']]==['FIXED']
 assert result['status']=='PENDING' and result['rows'][0]['close'] is None


def test_only_delivered_plans_can_start_tracking():
 class DB:
  count=0
  def scalars(self,*a):
   self.count+=1
   return [SimpleNamespace(payload={'target':'2026-11-01'})] if self.count==1 else []
 assert dispatch_tracking(DB(),'unused',None,date(2026,11,20))['events']==[]


def test_tracking_images_paginate_with_target_month_and_keep_rows():
 rows=[{'symbol':f'STOCK{i}','seasonal_side':'BEARISH','selection':'SEASONAL_LEADER','status':'READY','baseline_close':100,'close':90,'return_pct':-10,'direction_return_pct':10,'outcome':'FAVORABLE','series':'EQ'} for i in range(21)]
 data={'target':'2026-11-01','as_of':'2026-11-20','baseline_date':'2026-10-30','selection_as_of':'2026-10-26','final':False,'rows':rows}
 images=render_tracking(data)
 assert len(images)==3 and all(Image.open(BytesIO(b)).size==(1500,1620) for b in images)


def test_since_review_is_price_return_not_mtd_percentage_point_subtraction():
 from app.services.seasonality_tracking import with_previous_review,review_counts
 current={'as_of':'2026-11-20','rows':[{'symbol':'FIXED','close':120,'seasonal_side':'BULLISH','outcome':'FAVORABLE'},{'symbol':'MISSING','close':None,'seasonal_side':'BEARISH','outcome':'PENDING'}]}
 previous={'as_of':'2026-11-13','rows':[{'symbol':'FIXED','close':110}]}
 result=with_previous_review(current,previous)
 assert result['previous_review_date']=='2026-11-13'
 assert result['rows'][0]['since_review_pct']==pytest.approx(100*(120/110-1))
 assert result['rows'][1]['since_review_pct'] is None
 assert 'since_review_pct' not in current['rows'][0]
 assert review_counts(result['rows'])=={'tracked':2,'favorable':1,'against':0,'flat':0,'pending':1,'evaluated':1}
 assert with_previous_review(current)['rows'][0]['since_review_pct'] is None
