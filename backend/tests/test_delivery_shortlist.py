from datetime import date
from decimal import Decimal
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient

from app.services.delivery_shortlist import classify,evaluate_stock,get_delivery_shortlist
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.main import app

TARGET=date(2026,11,20)
DATES=[s.trading_date for s in build_nse_capital_market_calendar(2026).sessions if s.trading_date<=TARGET][-50:]


def facts(**updates):
    return dict(symbol='TEST',data_status='READY',reasons=[],bullish_price=True,bearish_price=False,quantity_ratio=2.,volume_ratio=2.,obv_trend='RISING',divergence='NONE',**updates) if not updates else {**facts(),**updates}


def rows(bearish=False,series='EQ'):
    result=[]
    for index,day in enumerate(DATES):
        close=Decimal(200-index if bearish else 100+index)
        volume=2000 if day==TARGET else 1000
        result.append(SimpleNamespace(date=day,open=close+(Decimal('.25') if bearish else Decimal('-.25')),high=close+1,low=close-1,close=close,volume=volume,deliv_pct=Decimal(50),deliv_qty=volume//2,series=series))
    return result


def test_all_five_checks_are_required_for_bullish_confirmation():
    result=classify(facts())
    assert result['category']=='BULLISH'
    assert len(result['matched_checks'])==5
    assert not result['remaining_checks']
    assert classify(facts(quantity_ratio=1.49))['category']=='MIXED_PENDING'
    assert classify(facts(quantity_ratio=1.5,volume_ratio=1.5))['category']=='BULLISH'


def test_bearish_uses_same_activity_thresholds_with_downside_confirmation():
    result=classify(facts(bullish_price=False,bearish_price=True,obv_trend='FALLING'))
    assert result['category']=='BEARISH' and result['direction']=='BEARISH'
    assert all(item['status']=='PASS' for item in result['bearish_checks'])


def test_opposing_divergence_is_not_a_confirmation():
    result=classify(facts(divergence='BEARISH'))
    assert result['category']!='BULLISH'
    assert any(item['key']=='divergence' and item['status']=='FAIL' for item in result['bullish_checks'])


def test_early_watch_has_a_direction_but_not_a_trade_confirmation():
    result=classify(facts(bullish_price=False,divergence='BULLISH',volume_ratio=.6,quantity_ratio=.8))
    assert result['category']=='EARLY_WATCH' and result['direction']=='BULLISH'
    assert 'Daily price' in result['remaining_checks']
    assert 'Traded volume' in result['remaining_checks']


@pytest.mark.parametrize('missing',['quantity_ratio','volume_ratio','obv_trend','divergence','bullish_price'])
def test_missing_inputs_are_pending_not_failed_or_nonmatches(missing):
    result=classify(facts(**{missing:None}))
    assert result['category']=='MIXED_PENDING'
    assert result['data_status']=='PENDING'
    assert any(item['status']=='PENDING' for item in result['bullish_checks'])


@pytest.mark.parametrize('status',['STALE','PENDING','NOT_APPLICABLE'])
def test_unusable_inputs_cannot_enter_directional_shortlist(status):
    result=classify(facts(data_status=status))
    assert result['category']=='MIXED_PENDING' and result['data_status']==status


def test_real_engines_confirm_price_quantity_volume_and_obv_on_same_date():
    result=evaluate_stock('TEST','Test',rows(),TARGET,DATES)
    assert result['category']=='BULLISH'
    assert result['as_of']==TARGET.isoformat()
    assert result['quantity_ratio']==2 and result['volume_ratio']==2
    assert result['quantity_source']=='NSE'
    assert result['sma20']>result['sma50']
    assert result['divergence']=='NONE'


def test_real_engines_confirm_downside_with_the_same_windows():
    result=evaluate_stock('TEST','Test',rows(bearish=True),TARGET,DATES)
    assert result['category']=='BEARISH'
    assert result['obv_trend']=='FALLING'


def test_missing_delivery_session_is_not_filled_with_older_data():
    history=rows()
    history[-4].deliv_pct=None
    history[-4].deliv_qty=None
    result=evaluate_stock('TEST','Test',history,TARGET,DATES)
    assert result['category']=='MIXED_PENDING' and result['data_status']=='PENDING'
    assert result['quantity_ratio'] is None
    assert result['volume_ratio']==2


def test_missing_price_slot_preserves_pending_and_missing_reason():
    history=rows()
    del history[-10]
    result=evaluate_stock('TEST','Test',history,TARGET,DATES)
    assert result['data_status']=='PENDING'
    assert result['divergence'] is None
    assert result['bullish_price'] is None


def test_t2t_is_kept_in_coverage_without_normal_confirmation():
    result=evaluate_stock('TEST','Test',rows(series='BE'),TARGET,DATES)
    assert result['data_status']=='NOT_APPLICABLE'
    assert result['category']=='MIXED_PENDING'
    assert result['regime']=='T2T'
    assert result['quantity_ratio']==2
    assert any('T2T' in reason for reason in result['reasons'])


def test_settlement_transition_does_not_create_artificial_strength():
    history=rows()
    history[-3].series='BE'
    result=evaluate_stock('TEST','Test',history,TARGET,DATES)
    assert result['data_status']=='PENDING'
    assert result['quantity_ratio'] is None
    assert any('Settlement series' in reason for reason in result['reasons'])


def test_stale_stock_cannot_be_a_current_confirmation():
    result=evaluate_stock('TEST','Test',rows()[:-1],TARGET,DATES)
    assert result['data_status']=='STALE'
    assert result['category']=='MIXED_PENDING'


def test_unknown_calendar_does_not_query_or_invent_a_session(monkeypatch):
    from app.services import delivery_shortlist
    monkeypatch.setattr(delivery_shortlist,'latest_completed_market_date',lambda now:(None,'Verified calendar unavailable'))
    result=get_delivery_shortlist(object())
    assert result['status']=='PENDING' and result['as_of'] is None
    assert result['rows']==[]


def test_api_exposes_shared_shortlist_and_reports_invalid_universe(monkeypatch):
    from app.services import delivery_shortlist
    payload={'status':'READY','as_of':'2026-11-20','rows':[]}
    monkeypatch.setattr(delivery_shortlist,'get_delivery_shortlist',lambda db,index_name,refresh:payload)
    assert TestClient(app).get('/api/technical-screener/delivery-shortlist').json()==payload
    def invalid(*args):raise ValueError('Unknown index universe')
    monkeypatch.setattr(delivery_shortlist,'get_delivery_shortlist',invalid)
    response=TestClient(app).get('/api/technical-screener/delivery-shortlist?index_name=INVALID')
    assert response.status_code==422
