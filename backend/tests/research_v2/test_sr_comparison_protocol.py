"""Checks for the offline study, not production feature tests."""
import importlib.util
from pathlib import Path
import sys

path=Path(__file__).resolve().parents[3]/'scripts/compare_sr_models.py'
spec=importlib.util.spec_from_file_location('sr_comparison',path)
study=importlib.util.module_from_spec(spec);sys.modules[spec.name]=study;spec.loader.exec_module(study)
from tests.research_v2.helpers import candles
from app.domains.research_v2.contracts import MarketTimeframe
from decimal import Decimal


def bars(closes):return candles(MarketTimeframe.DAILY,closes,half_range=.2)


def test_only_future_bars_can_touch_and_a_gap_is_not_a_touch():
    z=study.Level('x','SUPPORT',99,100,0,0)
    result=study.evaluate(bars([99.5,105,106]),0,z,1,2,touch_window=2)
    assert result['outcome']=='NO_TOUCH'
    assert study.evaluate(bars([105,95,99]),0,z,1,2)['outcome']=='GAP_THROUGH'


def test_touch_bar_favourable_spike_does_not_count_as_reaction():
    source=list(bars([105,100,100.5,100.6]))
    source[1]=source[1].model_copy(update={'high':Decimal('110'),'low':Decimal('99.5')})
    z=study.Level('x','SUPPORT',99,100,0,0)
    result=study.evaluate(source,0,z,1,3,touch_window=2,reaction_window=2)
    assert result['outcome']=='NO_DECISION_10_BARS'


def test_later_close_reaction_and_close_failure_have_symmetric_rules():
    support=study.Level('s','SUPPORT',99,100,0,0)
    resistance=study.Level('r','RESISTANCE',100,101,0,0)
    assert study.evaluate(bars([103,100,101.5]),0,support,1,2)['outcome']=='REACTION_1ATR'
    assert study.evaluate(bars([97,100,98.5]),0,resistance,1,2)['outcome']=='REACTION_1ATR'
    assert study.evaluate(bars([103,99,98]),0,support,1,2)['outcome']=='CLOSE_BREAK'
    assert study.evaluate(bars([97,101,102]),0,resistance,1,2)['outcome']=='CLOSE_BREAK'


def test_end_of_segment_is_censored_without_future_leakage():
    z=study.Level('s','SUPPORT',99,100,0,0)
    result=study.evaluate(bars([103,100,100.5,102]),0,z,1,2)
    assert result['outcome']=='CENSORED_AFTER_TOUCH'
    assert result['resolved']==2


def test_internal_pivot_is_available_only_after_right_confirmation():
    source=bars([105,104,103,102,101,100,101,102,103,104,105,106])
    rows=study.confirmed_pivot_rows(source,5)
    assert not rows[9]
    low=next(z for z in rows[10] if z.role=='SUPPORT')
    assert low.origin==5 and low.available==10


def test_guardeer_range_prefix_is_causal_and_trailing_extreme_moves():
    source=bars([105,104,103,104,106,108,107,106,105,104])
    whole=study.guardeer_high_low(source,3)
    assert whole[:7]==study.guardeer_high_low(source[:7],3)
    assert whole[5][0].upper>=108
    assert whole[5][0].available<=5


def test_bands_and_lines_select_only_from_correct_side():
    z=study.Level('x','SUPPORT',99,101,0,0)
    assert not study.select([z],100)
    assert study.select([z],102)==[z]
