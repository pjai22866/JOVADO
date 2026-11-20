from datetime import date,timedelta
import pytest
from app.services.fno_activity_tracker import contract_window,classify


def sample():
    days=[date(2026,11,1)+timedelta(days=i) for i in range(11)]
    return days,[dict(date=d,symbol='ABC',expiry=date(2026,12,1),close=100+i,oi=1000+100*i) for i,d in enumerate(days)]


def test_same_contract_endpoint_and_persistence():
    days,rows=sample();v=contract_window(rows,days)
    assert v['price_change_pct']==pytest.approx(10)
    assert v['oi_change_pct']==pytest.approx(100)
    assert v['counts']=={'LONG_BUILDUP':10}


def test_gaps_duplicates_and_rollover_not_stitched():
    days,rows=sample()
    assert contract_window(rows[:5]+rows[6:],days)['status']=='PENDING'
    assert contract_window(rows+[rows[0]],days)['status']=='PENDING'
    rows[-1]['expiry']=date(2027,1,1)
    assert contract_window(rows,days)['status']=='PENDING'


def test_zero_oi_and_nonfinite_not_directional():
    days,rows=sample();rows[0]['oi']=0
    assert contract_window(rows,days)['status']=='PENDING'
    rows[0]['oi']=1000;rows[4]['close']=float('nan')
    assert contract_window(rows,days)['status']=='PENDING'


@pytest.mark.parametrize('price,oi,expected',[(1,1,'LONG_BUILDUP'),(-1,1,'SHORT_BUILDUP'),(1,-1,'SHORT_COVERING'),(-1,-1,'LONG_UNWINDING'),(0,1,'MIXED'),(1,None,'PENDING')])
def test_groups(price,oi,expected):
    assert classify(price,oi)==expected


def test_twenty_session_window_requires_all_twenty_one_closes():
    days=[date(2026,10,1)+timedelta(days=i) for i in range(21)]
    rows=[dict(date=d,symbol='ABC',expiry=date(2026,12,1),close=100+i,oi=1000+100*i) for i,d in enumerate(days)]
    result=contract_window(rows,days)
    assert result['price_change_pct']==pytest.approx(20)
    assert result['oi_change_pct']==pytest.approx(200)
    assert len(result['session_groups'])==20
    assert contract_window(rows[:10]+rows[11:],days)['status']=='PENDING'
