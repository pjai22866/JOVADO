import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location('tv_input_check',Path(__file__).parents[3]/'scripts/verify_tradingview_inputs.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


def test_timezone_open_alignment_and_missing_volume_never_certify_indicator(tmp_path):
    p=tmp_path/'tv.csv';p.write_text('time,open,high,low,close\n2026-11-04T13:00:00+05:30,100,102,99,101\n')
    bars=module.read_reference(p)
    snapshot={'snapshot_id':'frozen','instrument':{'trading_symbol':'TCS'},'timeframes':[{'timeframe':'15m','confirmed_candles':[{'start_at':'2026-11-04T07:30:00Z','open':'100','high':'102','low':'99','close':'101','volume':1000}]}]}
    result=module.compare(snapshot,'15m',bars)
    assert result['ohlc_matching_bars']==1
    assert result['exact_volume_bars_checked']==0
    assert result['tradingview_indicator_parity']=='NOT_VERIFIED'
    assert result['status']=='MATCHED_OBSERVATIONS_ONLY'
    snapshot['timeframes'][0]['confirmed_candles'][0]['high']='103'
    assert module.compare(snapshot,'15m',bars)['status']=='INPUT_MISMATCH'


@pytest.mark.parametrize('content',[
    '2026-11-04T13:00:00,100,102,99,101,1000',
    '2026-11-04T13:00:00Z,100,102,99,101,1K',
    '2026-11-04T13:00:00Z,100,98,99,101,1000',
    '2026-11-04T13:00:00Z,100,102,99,101,1000\n2026-11-04T13:00:00Z,100,102,99,101,1000',
])
def test_ambiguous_timestamps_rounded_volume_bad_ohlc_and_duplicates_rejected(tmp_path,content):
    p=tmp_path/'tv.csv';p.write_text('time,open,high,low,close,volume\n'+content+'\n')
    with pytest.raises((ValueError,ArithmeticError)):module.read_reference(p)
