from decimal import Decimal
from types import SimpleNamespace
from datetime import date
import pytest
from app.services.delivery_continuity import continuity, review_category
from app.domains.technical_screener.delivery import regular_delivery_dates
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
TARGET=date(2026,11,20)
DATES=[s.trading_date for s in build_nse_capital_market_calendar(2026).sessions if s.trading_date<=TARGET][-50:]

def history(q=(100,200,300,400)):
    regular=[*regular_delivery_dates(TARGET),TARGET]
    out=[]
    for i,d in enumerate(regular):
        quantity=100 if i<len(regular)-20 else q[(i-(len(regular)-20))//5]
        out.append(SimpleNamespace(date=d,series='EQ',volume=1000,deliv_qty=quantity,deliv_pct=Decimal(quantity)/10,close=Decimal(100+i)))
    return out

def test_disjoint_blocks_and_weighted_windows_include_signal_session():
    c=continuity(history(),TARGET,DATES)
    assert [b['average_quantity'] for b in c['blocks']]==[100,200,300,400]
    assert [c['windows'][str(n)]['weighted_pct'] for n in (5,10,15,20)]==[40,35,30,25]
    assert len({d for b in c['blocks'] for d in (b['start'],b['end'])})==8
    assert c['continuity']['label']=='SUSTAINED_IMPROVEMENT'
    assert c['continuity']['above_baseline_days']==5
    assert c['continuity']['checked_days']==5
    assert c['continuity']['largest_day_share_pct']==20

def test_new_recovery_keeps_weak_longer_background():
    c=continuity(history((500,200,100,300)),TARGET,DATES)['continuity']
    assert c['label']=='NEW_RECOVERY' and c['short_trend']=='IMPROVING' and c['long_trend']=='WEAKENING'

def test_fading_and_weakness_are_distinct():
    assert continuity(history((100,300,400,200)),TARGET,DATES)['continuity']['label']=='FADING_STRENGTH'
    assert continuity(history((400,300,200,100)),TARGET,DATES)['continuity']['label']=='PERSISTENT_WEAKNESS'

def test_missing_slot_is_not_backfilled_and_cannot_be_mixed():
    h=history();h[-8].deliv_qty=None;h[-8].deliv_pct=None
    c=continuity(h,TARGET,DATES)
    assert c['continuity']['label']=='PENDING'
    assert c['windows']['20']['weighted_pct'] is None
    assert c['windows']['5']['weighted_pct']==40
    assert c['continuity']['checked_days']==0

@pytest.mark.parametrize('series',['BE','BZ',None])
def test_unknown_or_forced_settlement_does_not_form_normal_trend(series):
    h=history();h[-12].series=series
    assert continuity(h,TARGET,DATES)['continuity']['label']=='PENDING'

def test_missing_price_endpoint_keeps_return_pending():
    h=history();h[-6].close=None
    assert continuity(h,TARGET,DATES)['price_returns']['5'] is None

def test_spike_contribution_is_not_sustained():
    h=history();h[-1].volume=10000;h[-1].deliv_qty=5000
    c=continuity(h,TARGET,DATES)['continuity']
    assert c['label']=='SINGLE_DAY_SPIKE'
    assert c['largest_day_share_pct']==pytest.approx(5000/6600*100)

def test_no_latest_day_volume_spike_required_for_continuity_confirmation():
    row={'data_status':'READY','continuity':{'label':'SUSTAINED_IMPROVEMENT'},'close':120,'sma20':110,'sma50':100,'obv_trend':'RISING','divergence':'NONE','category':'MIXED_PENDING','volume_ratio':.7}
    assert review_category(row)=='BULLISH'
    row['divergence']='BEARISH'
    assert review_category(row)=='MIXED'
    row['data_status']='STALE'
    assert review_category(row)=='STALE'

def test_percentage_uses_share_totals_instead_of_mean_of_daily_percentages():
    h=history()
    h[-1].volume=5000;h[-1].deliv_qty=500;h[-1].deliv_pct=Decimal(10)
    c=continuity(h,TARGET,DATES)
    assert c['windows']['5']['weighted_pct']==pytest.approx(2100/9000*100)
    assert c['windows']['5']['average_quantity']==420
    assert c['continuity']['recent_volume_ratio']==1.8


def test_rounded_display_moving_averages_do_not_decide_price_alignment():
    row={'data_status':'READY','daily_structure':'MIXED','continuity':{'label':'SUSTAINED_IMPROVEMENT'},'close':10,'sma20':9.99,'sma50':9.98,'obv_trend':'RISING','divergence':'NONE','category':'MIXED_PENDING'}
    assert review_category(row)=='MIXED'
