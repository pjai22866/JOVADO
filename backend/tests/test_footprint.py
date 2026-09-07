"""Tests for the footprint calculation engine (classify/aggregate/imbalance),
against small hand-traced examples -- same discipline as test_rsi.py's
hand-verified fixtures, ahead of any real TradingView comparison.
"""
import pytest

from app.engines.footprint.aggregate import aggregate_footprint
from app.engines.footprint.classify import classify_intrabars
from app.engines.footprint.imbalance import compute_imbalances
from app.engines.footprint.rows import bucket_price, default_row_size


# ---------------------------------------------------------------------------
# classify_intrabars
# ---------------------------------------------------------------------------

def test_classify_close_above_open_is_buy():
    assert classify_intrabars([100.0], [100.5]) == ["buy"]


def test_classify_close_below_open_is_sell():
    assert classify_intrabars([100.0], [99.5]) == ["sell"]


def test_classify_tie_compares_to_previous_close():
    # bar0: 100->101 (buy). bar1: close==open==101, compare to prev close 101 -> tie -> same as previous (buy).
    # bar2: close==open==99, compare to prev close (101) -> 99 < 101 -> sell.
    opens = [100.0, 101.0, 99.0]
    closes = [101.0, 101.0, 99.0]
    assert classify_intrabars(opens, closes) == ["buy", "buy", "sell"]


def test_classify_first_bar_tie_with_no_prior_defaults_to_buy():
    assert classify_intrabars([100.0], [100.0]) == ["buy"]


def test_classify_first_bar_tie_uses_prior_close():
    assert classify_intrabars([100.0], [100.0], prior_close=105.0) == ["sell"]
    assert classify_intrabars([100.0], [100.0], prior_close=95.0) == ["buy"]


# ---------------------------------------------------------------------------
# rows
# ---------------------------------------------------------------------------

def test_default_row_size_tiers():
    assert default_row_size(100) == 0.10
    assert default_row_size(500) == 0.50
    assert default_row_size(2000) == 1.00
    assert default_row_size(10000) == 5.00


def test_bucket_price_floors_to_row():
    assert bucket_price(100.7, 1.0) == 100.0
    assert bucket_price(100.49, 0.5) == 100.0
    assert bucket_price(100.5, 0.5) == 100.5


# ---------------------------------------------------------------------------
# aggregate_footprint -- hand-traced 6-bar example, 3 price rows (row_size=1)
#
# bar   close   volume  label   running CVD
#  0    100.2    10     buy      10
#  1    100.5    50     sell    -40
#  2    101.1    30     buy     -10
#  3    101.9    20     sell    -30
#  4    102.0   100     buy      70
#  5    102.5    90     sell    -20  (== final delta, sanity check)
#
# Row 100: buy=10  sell=50  total=60
# Row 101: buy=30  sell=20  total=50
# Row 102: buy=100 sell=90  total=190  <- POC
# total=300, buy=140, sell=160, delta=-20, delta_pct=-6.666...%
# Value area @70% (target 210): start at POC(102,190) -> can't expand up
# (already top row) -> expand down to 101 (+50=240 >= 210) -> VAL=101, VAH=102
# ---------------------------------------------------------------------------

_CLOSES = [100.2, 100.5, 101.1, 101.9, 102.0, 102.5]
_VOLUMES = [10, 50, 30, 20, 100, 90]
_LABELS = ["buy", "sell", "buy", "sell", "buy", "sell"]


def test_aggregate_levels_and_delta():
    result = aggregate_footprint(_CLOSES, _VOLUMES, _LABELS, row_size=1.0)

    assert result.buy_volume == 140
    assert result.sell_volume == 160
    assert result.delta == -20
    assert result.delta_pct == pytest.approx(-20 / 300 * 100)

    assert set(result.levels.keys()) == {100.0, 101.0, 102.0}
    assert result.levels[100.0].buy_volume == 10
    assert result.levels[100.0].sell_volume == 50
    assert result.levels[102.0].total_volume == 190


def test_aggregate_poc_vah_val():
    result = aggregate_footprint(_CLOSES, _VOLUMES, _LABELS, row_size=1.0, value_area_pct=70.0)
    assert result.poc == 102.0
    assert result.val == 101.0
    assert result.vah == 102.0
    assert result.value_area_volume == 240


def test_aggregate_session_cvd_matches_total_delta():
    result = aggregate_footprint(_CLOSES, _VOLUMES, _LABELS, row_size=1.0)
    assert result.session_cvd == result.delta == -20


def test_aggregate_max_positive_negative_delta_is_running_peak_trough():
    result = aggregate_footprint(_CLOSES, _VOLUMES, _LABELS, row_size=1.0)
    assert result.max_positive_delta == 70
    assert result.max_negative_delta == -40


def test_aggregate_empty_raises():
    with pytest.raises(ValueError):
        aggregate_footprint([], [], [], row_size=1.0)


# ---------------------------------------------------------------------------
# compute_imbalances -- hand-built 3-row example
#
# Row 100: buy=10  sell=100  (below has nothing)
# Row 101: buy=50  sell=10   -> buy_imbalance vs row100.sell(100)? 50 >= 3*100=300? No.
# Row 102: buy=40  sell=5    -> buy_imbalance vs row101.sell(10)? 40 >= 3*10=30? Yes.
#                             -> row101 sell_imbalance vs row102.buy(40)? 10 >= 3*40=120? No.
# ---------------------------------------------------------------------------

def test_compute_imbalances_buy_side():
    from app.engines.footprint.aggregate import LevelResult

    levels = {
        100.0: LevelResult(100.0, buy_volume=10, sell_volume=100),
        101.0: LevelResult(101.0, buy_volume=50, sell_volume=10),
        102.0: LevelResult(102.0, buy_volume=40, sell_volume=5),
    }
    flags = compute_imbalances(levels, threshold_pct=300.0)

    assert flags[100.0].buy_imbalance is False  # no row below
    assert flags[101.0].buy_imbalance is False  # 50 < 3*100
    assert flags[102.0].buy_imbalance is True   # 40 >= 3*10


def test_compute_imbalances_stacked_requires_consecutive_run():
    from app.engines.footprint.aggregate import LevelResult

    # Every row's buy volume is huge relative to the row below's sell volume
    # (all zero), so every row from index 1 upward is individually imbalanced;
    # with stacked_min_levels=3 the whole run of 4 should be flagged stacked.
    levels = {
        float(i): LevelResult(float(i), buy_volume=10, sell_volume=0) for i in range(5)
    }
    flags = compute_imbalances(levels, threshold_pct=300.0, stacked_min_levels=3)
    assert flags[0.0].buy_imbalance is False  # no row below
    assert all(flags[float(i)].buy_imbalance for i in range(1, 5))
    assert all(flags[float(i)].stacked_buy for i in range(1, 5))
