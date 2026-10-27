from copy import deepcopy
from datetime import date, datetime, timedelta, timezone

import pytest

from app.services.home_fno_priority import enrich_fno_priorities, review_priority
from app.services.home_market_sources import classify_futures_quote

NOW = datetime(2026,10,26,5,tzinfo=timezone.utc)


def row(group='SHORT_COVERING'):
    positive=group in ('SHORT_COVERING','LONG_BUILDUP')
    oi_up=group in ('LONG_BUILDUP','SHORT_BUILDUP')
    return {'symbol':'TEST','instrument_key':'NSE_FO|123','status':'SNAPSHOT','group':group,
        'price':100,'oi':1080 if oi_up else 920,'price_change_pct':2 if positive else -2,
        'oi_change_pct':8 if oi_up else -8,'quote_as_of':NOW.isoformat(),
        'expiry':'2026-11-24','previous_session':'2026-10-23','same_contract_baseline':True,
        'baseline_contract':{'instrument_key':'NSE_FO|123','expiry':'2026-11-24','date':'2026-10-23'},
        'rollover_window':False,'futures_volume':200000,'turnover_proxy_inr':20_000_000,
        'average_price':98 if positive else 102}


def context(positive=True):
    return {'session_date':'2026-10-26','as_of':NOW.isoformat(),
            'vs_nifty_pp':1 if positive else -1,'vs_sector_pp':.5 if positive else -.5}


@pytest.mark.parametrize('group',['LONG_BUILDUP','SHORT_COVERING','SHORT_BUILDUP','LONG_UNWINDING'])
def test_four_groups_use_directional_evidence_not_the_largest_oi_change(group):
    positive=group in ('LONG_BUILDUP','SHORT_COVERING')
    result=review_priority(row(group),NOW,context(positive))
    assert result['level']=='REVIEW_FIRST'
    assert all(check['state']=='SUPPORTING' for check in result['checks'])
    assert 'probability' in result['scope'] and 'not a win probability' in result['scope']
    assert 'score' not in result


@pytest.mark.parametrize('change',[
    {'quote_as_of':(NOW-timedelta(minutes=6)).isoformat()},
    {'quote_as_of':(NOW+timedelta(seconds=1)).isoformat()},
    {'quote_as_of':None},{'status':'LAST_SESSION'},{'status':'STALE'},
    {'same_contract_baseline':False},{'previous_session':'2026-10-22'},
    {'expiry':'2026-10-23'},{'baseline_contract':{'instrument_key':'OTHER','expiry':'2026-11-24','date':'2026-10-23'}},
    {'baseline_contract':{'instrument_key':'NSE_FO|123','expiry':'2026-12-29','date':'2026-10-23'}},
    {'price':float('nan')},{'oi':float('inf')},{'price_change_pct':-1},
])
def test_bad_freshness_or_contract_identity_cannot_receive_current_priority(change):
    assert review_priority({**row(),**change},NOW,context())['level']=='UNAVAILABLE'


def test_near_expiry_and_provider_rollover_warning_are_caution():
    near=row()
    near['expiry']=near['baseline_contract']['expiry']='2026-10-27'
    assert review_priority(near,NOW,context())['level']=='CAUTION'
    assert review_priority({**row(),'rollover_window':True},NOW,context())['level']=='CAUTION'


def test_low_liquidity_and_zero_open_interest_are_not_priority():
    result=review_priority({**row(),'futures_volume':10,'turnover_proxy_inr':1000},NOW,context())
    assert result['level']=='CAUTION'
    assert result['thresholds']['min_current_session_turnover_proxy_inr']==10_000_000
    assert review_priority({**row(),'oi':0},NOW,context())['level']=='CAUTION'


@pytest.mark.parametrize('change',[{'futures_volume':None},{'futures_volume':0},{'turnover_proxy_inr':None},
    {'turnover_proxy_inr':999_000_000},{'average_price':None},{'average_price':float('nan')}])
def test_missing_or_mismatched_liquidity_vwap_remains_unknown(change):
    result=review_priority({**row(),**change},NOW,context())
    assert result['level']=='WATCH'
    assert any(check['state']=='UNKNOWN' for check in result['checks'])


def test_mixed_relative_or_vwap_evidence_stays_watch():
    assert review_priority(row(),NOW,{**context(),'vs_sector_pp':-.5})['level']=='WATCH'
    assert review_priority({**row(),'average_price':101},NOW,context())['level']=='WATCH'
    assert review_priority({**row(),'average_price':100},NOW,context())['level']=='WATCH'


def test_missing_old_or_other_session_context_is_not_supporting():
    for reference in (None,{**context(),'as_of':(NOW-timedelta(minutes=6)).isoformat()},
                      {**context(),'session_date':'2026-10-23'},
                      {**context(),'vs_sector_pp':None}):
        result=review_priority(row(),NOW,reference)
        assert result['level']=='WATCH'
        assert any(check['state']=='UNKNOWN' for check in result['checks'] if check['name'].startswith('Relative'))


def test_closed_market_never_returns_a_live_priority():
    assert review_priority(row(),datetime(2026,10,25,5,tzinfo=timezone.utc),context())['level']=='UNAVAILABLE'
    assert review_priority(row(),datetime(2026,10,26,12,tzinfo=timezone.utc),context())['level']=='UNAVAILABLE'


def test_display_enrichment_is_detached_from_quote_cache():
    rows=[row()]
    original=deepcopy(rows)
    result=enrich_fno_priorities(rows,NOW,{'TEST':context()})
    assert rows==original
    assert result[0]['priority']['label']=='Review first'
    assert result[0]['priority']['context_as_of']==NOW.isoformat()


def test_adapter_exposes_matching_futures_volume_vwap_and_contract_evidence():
    contract={'instrument_key':'NSE_FO|123','trading_symbol':'TEST NOV FUT',
        'expiry':datetime(2026,11,24,tzinfo=timezone.utc).timestamp()*1000}
    raw={'instrument_token':'NSE_FO|123','last_price':102,'net_change':2,'oi':1080,
        'last_trade_time':NOW.isoformat(),'timestamp':NOW.isoformat(),'volume':200000,'average_price':101}
    baseline=[{'symbol':'TEST','expiry':date(2026,11,24),'date':date(2026,10,23),'close':100,'oi':1000}]
    result=classify_futures_quote('TEST',contract,raw,baseline,NOW)
    assert result['same_contract_baseline']
    assert result['futures_volume']==200000 and result['turnover_proxy_inr']==20_400_000
    assert result['average_price']==101
    assert result['baseline_contract']['instrument_key']=='NSE_FO|123'
    wrong=classify_futures_quote('TEST',contract,{**raw,'instrument_token':'OTHER'},baseline,NOW)
    assert wrong['group']=='UNAVAILABLE' and not wrong['same_contract_baseline']
