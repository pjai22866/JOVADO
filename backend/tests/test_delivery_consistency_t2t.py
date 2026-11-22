from datetime import date
from types import SimpleNamespace
from decimal import Decimal
import pandas as pd
import pytest

from app.domains.technical_screener.delivery import (
    DELIVERY_CONDITIONS, regular_delivery_dates, regular_delivery_metrics,
    evaluate_delivery, delivery_regime,
)
from app.domains.delivery_windows import weighted_frame_average, rolling_delivery_baseline
from app.engines.research.delivery_snapshot import build_delivery_snapshot
from app.engines.research.delivery_volume import weekly_delivery_pct, accumulation_distribution_days
from app.engines.research.legacy_verdict import build_verdict
from app.engines.research.breakout_retracement import detect_breakout_retracement
from app.engines.research.candle_similarity import _delivery_shock_series, _delivery_percentile_series
from app.engines.smart_engine.signal_engine import _delivery_confluence
from app.engines.smart_engine.config import CONFIG
from app.engines.smart_engine.analyzers import InstitutionalScore
from app.engines.data.jobs.backfill_delivery_series import verified_series_rows


def history(n=30,series='EQ'):
    dates=[*regular_delivery_dates(date(2026,11,20)),date(2026,11,20)][-n:]
    return pd.DataFrame({'DATE':pd.to_datetime(dates),'open':100.,'high':102.,'low':99.,'close':101.,'volume':100000,'deliv_pct':50.,'series':series})


def smart_delivery(frame):
    flags={'green_flags':[],'red_flags':[],'reasoning':[]}
    score,info=_delivery_confluence(frame,CONFIG,flags)
    return score,info,flags


def test_weighted_trend_is_shared_with_legacy_smart_and_snapshot():
    frame=history()
    frame.loc[frame.index[-5:],'deliv_pct']=[80,20,80,20,80]
    frame.loc[frame.index[-5:],'volume']=[1000,9000,1000,9000,1000]
    expected=100*(800+1800+800+1800+800)/21000
    assert weighted_frame_average(frame,5)==pytest.approx(expected)
    assert build_delivery_snapshot(frame)['short_trend']=='FALLING'
    assert build_verdict(frame)['factors']['Delivery']=='fail'
    _,info,_=smart_delivery(frame)
    assert info['method']=='VOLUME_WEIGHTED'


def test_similarity_uses_exact_prior_twenty_excluding_latest():
    frame=history(21)
    frame['deliv_qty']=frame.volume*.25
    frame.loc[20,'deliv_pct']=75
    frame.loc[20,'deliv_qty']=75000
    assert rolling_delivery_baseline(frame).iloc[-1]==25
    assert _delivery_shock_series(frame).iloc[-1]==3
    assert build_delivery_snapshot(frame)['vs_own_20d']==3


@pytest.mark.parametrize('series',['BE','BZ','ST','SZ'])
def test_t2t_keeps_facts_but_never_awards_percentage_accumulation(series):
    frame=history(series=series)
    frame['deliv_pct']=100.
    frame['deliv_qty']=frame.volume
    snapshot=build_delivery_snapshot(frame)
    assert snapshot['today_pct']==100
    assert snapshot['avg_5d_pct']==100
    assert snapshot['settlement']['regime']=='T2T'
    assert snapshot['vs_own_20d'] is None
    assert snapshot['short_trend']=='NOT_APPLICABLE'
    assert snapshot['participation']['observation']=='NEUTRAL'
    assert not snapshot['participation']['delivery']['staircase']['active']
    score,info,flags=smart_delivery(frame)
    assert score==0 and not info['shock'] and not any(info[k] for k in ('accum_5d','accum_10d','accum_20d'))
    assert not flags['green_flags'] and not flags['red_flags']
    assert _delivery_shock_series(frame).isna().all()
    assert _delivery_percentile_series(frame).isna().all()
    assert build_verdict(frame)['factors']['Delivery']=='neutral'
    assert all(row['signal']=='T2T mandatory delivery' for row in accumulation_distribution_days(frame))
    assert 'NOT APPLICABLE' in detect_breakout_retracement(frame)['verdict']['label']
    assert 'not applicable' in weekly_delivery_pct(frame)['label']
    institutional=InstitutionalScore.compute(frame)
    assert not any('high-delivery' in factor or 'block-deal-like' in factor for factor in institutional['factors'])


def test_t2t_quantity_spike_remains_available_after_comparable_twenty_days():
    prior=[SimpleNamespace(volume=1000,deliv_pct=Decimal(100),deliv_qty=1000,series='BE') for _ in range(20)]
    latest=SimpleNamespace(volume=3000,deliv_pct=Decimal(100),deliv_qty=3000,series='BE',close=Decimal(100))
    metrics=regular_delivery_metrics(latest,prior)
    assert metrics['regular_quantity_ratio']==3
    assert metrics['delivery_pct_ratio'] is None
    assert evaluate_delivery(DELIVERY_CONDITIONS['stockezee_quantity_spike'],[latest],regular_history=prior)['status']=='MATCH'
    result=evaluate_delivery(DELIVERY_CONDITIONS['high_delivery'],[latest],regular_history=prior)
    assert result['status']=='DATA_REQUIRED' and 'T2T' in result['reason']


def test_eq_to_t2t_and_return_do_not_splice_baselines():
    frame=history()
    frame.loc[frame.index[-1],'series']='BE'
    frame.loc[frame.index[-1],'deliv_pct']=100
    snapshot=build_delivery_snapshot(frame)
    assert not snapshot['settlement']['baseline_comparable']
    assert snapshot['quantity_vs_prior_20d'] is None
    assert snapshot['vs_own_20d'] is None
    frame.loc[frame.index[-2],'series']='BE'
    frame.loc[frame.index[-1],'series']='EQ'
    snapshot=build_delivery_snapshot(frame)
    assert not snapshot['settlement']['baseline_comparable']
    assert snapshot['five_vs_20d'] is None
    assert smart_delivery(frame)[0]==0


def test_unknown_series_is_not_inferred_from_a_hundred_percent_delivery():
    row=SimpleNamespace(volume=1000,deliv_qty=1000,deliv_pct=100,series=None)
    assert delivery_regime(row)=='UNKNOWN'
    frame=history(series=None)
    frame['deliv_pct']=100.
    assert build_delivery_snapshot(frame)['settlement']['regime']=='UNKNOWN'
    assert build_delivery_snapshot(frame)['vs_own_20d'] is None
    assert smart_delivery(frame)[0] == 0


def test_missing_dated_session_and_missing_current_week_are_not_replaced():
    frame=history()
    frame=frame.drop(index=frame.index[-3])
    assert weighted_frame_average(frame,5) is None
    assert pd.isna(_delivery_shock_series(frame).iloc[-1])
    score,info,_=smart_delivery(frame)
    assert score==0 and info['status']=='PENDING_OR_NOT_APPLICABLE'
    frame=history()
    frame.loc[frame.index[-1],'deliv_pct']=float('nan')
    assert weekly_delivery_pct(frame)['deliv_pct'] is None


def test_series_backfill_rejects_wrong_date_before_touching_master(monkeypatch):
    from app.engines.data.jobs import refresh_nse_eod_prices as eod
    monkeypatch.setattr(eod,'MINIMUM_ACCEPTED_ROWS',1)
    raw='SYMBOL,SERIES,DATE1,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,CLOSE_PRICE,TTL_TRD_QNTY,DELIV_PER\nTEST,BE,20-Nov-2026,100,102,99,101,1000,100\n'
    assert verified_series_rows(raw,date(2026,11,20))[0].series=='BE'
    with pytest.raises(eod.NseEodValidationError,match='date'):
        verified_series_rows(raw,date(2026,11,19))


def test_t2t_missing_published_delivery_keeps_current_volume_without_fabricating_hundred_percent():
    frame=history(series='BE')
    frame['deliv_pct']=float('nan')
    snapshot=build_delivery_snapshot(frame)
    assert snapshot['settlement']['regime']=='T2T'
    assert snapshot['settlement']['data_as_of']=='2026-11-20'
    assert snapshot['today_pct'] is None
    assert snapshot['data_as_of'] is None
    assert snapshot['volume']['avg_20d']==100000
    assert snapshot['volume']['vs_own_20d']==1
    assert snapshot['vs_own_20d'] is None
    assert snapshot['status']=='UNAVAILABLE'


def test_research_lookup_includes_verified_t2t_cash_instruments(monkeypatch):
    from app.api import chart_intelligence
    expected={"NORMAL":"NSE_EQ|EQ_ISIN","T2TSTOCK":"NSE_EQ|BE_ISIN"}
    monkeypatch.setattr(chart_intelligence,"fetch_nse_cash_instruments",lambda:expected)
    chart_intelligence._nse_equity_instruments.cache_clear()
    try:
        assert chart_intelligence._nse_equity_instruments()==expected
    finally:
        chart_intelligence._nse_equity_instruments.cache_clear()
