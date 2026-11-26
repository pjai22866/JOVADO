from datetime import datetime,timedelta
from app.services.hourly_candle_journey import evidence,hour_story
from app.services.hourly_pulse import IST

def test_quarters_aggregate_exact_ohlc_and_missing_bar_is_not_filled():
    at=datetime(2026,11,26,9,15,tzinfo=IST)
    values=[(100,105,98,103),(103,108,102,107),(107,109,104,105),(105,112,103,110)]
    rows=[dict(ts=at+i*timedelta(minutes=15),open=o,high=h,low=l,close=c,volume=10) for i,(o,h,l,c) in enumerate(values)]
    official={at:dict(open=100,high=112,low=98,close=110,volume=40)}
    result=evidence(rows,[at],official)
    assert result['status']=='MATCHED'
    assert {k:result['developing_day'][k] for k in official[at]}==official[at]
    missing=evidence(rows[:-1],[at],official)
    assert missing['quarters'][-1]['bar'] is None
    assert missing['hours'][0]['bar'] is None and missing['developing_day'] is None
    assert evidence(rows+[rows[0]],[at],official)['hours'][0]['status']=='PENDING'
    assert evidence(rows,[at],{at:{**official[at],'close':111}})['hours'][0]['status']=='DIFFERENT'

def test_story_uses_observed_range_and_reports_unverified_status():
    old={'bar':dict(open=10,high=12,low=9,close=11),'status':'MATCHED'}
    now={'bar':dict(open=11,high=14,low=10,close=13),'status':'MATCHED'}
    assert hour_story(now,old)=='Rose; higher high / higher low'
    assert 'differs' in hour_story({**now,'status':'DIFFERENT'},old)


def test_chart_levels_keep_below_spot_support_and_max_pain_independent():
    from app.services.hourly_candle_journey import chart_levels
    from app.services.hourly_pulse_insights import chain_totals
    chain={'spot':100,'expiry':'2026-12-01','strikes':{'90':[1,10],'100':[5,5],'110':[20,100]}}
    levels=chart_levels(chain)
    assert levels['S']==90 and levels['R']==110
    assert levels['MP']==chain_totals(chain)['max_pain']
    assert chart_levels({})=={'S':None,'R':None,'MP':None}
    assert chart_levels({**chain,'strikes':{'110':[20,100]}})['S'] is None
