from types import SimpleNamespace

import pytest

from app.domains.technical_screener.delivery import DELIVERY_CONDITIONS, evaluate_delivery


def price(pct=40, volume=100, close=100):
    return SimpleNamespace(close=close, deliv_pct=pct, volume=volume)


@pytest.mark.parametrize(("rule", "prior", "latest"), [
    ("rising_3", [price(30), price(40), price(50)], price(60)),
    ("above_5d", [price()] * 5, price(41)),
    ("above_20d", [price()] * 20, price(41)),
    ("high_delivery", [], price(60)),
    ("low_delivery", [], price(25)),
    ("quantity_spike", [price()] * 20, price(80)),
    ("high_volume_high_delivery", [price()] * 20, price(60, 150)),
    ("high_volume_low_delivery", [price()] * 20, price(25, 150)),
    ("high_volume_below_20d", [price()] * 20, price(39, 150)),
    ("price_up_high_delivery", [price()], price(60, close=101)),
    ("price_down_high_delivery", [price()], price(60, close=99)),
])
def test_each_reference_condition_matches(rule, prior, latest):
    assert evaluate_delivery(DELIVERY_CONDITIONS[rule], [*prior, latest])["status"] == "MATCH"


def test_missing_session_is_not_skipped_or_made_zero():
    rows = [price()] * 20 + [price(80)]
    rows[3] = None
    result = evaluate_delivery(DELIVERY_CONDITIONS["quantity_spike"], rows)
    assert result["status"] == "DATA_REQUIRED"
    assert result["quantity_ratio"] is None
    assert result["delivery_quantity"] == 80


def test_averages_exclude_latest_and_equality_is_not_rising():
    rows = [price(40)] * 20 + [price(41)]
    result = evaluate_delivery(DELIVERY_CONDITIONS["above_20d"], rows)
    assert result["avg_delivery_20"] == 40
    assert result["status"] == "MATCH"
    rows = [price(30), price(40), price(40), price(50)]
    assert evaluate_delivery(DELIVERY_CONDITIONS["rising_3"], rows)["status"] == "NO_MATCH"


def test_high_and_low_do_not_require_a_baseline_or_infer_from_volume():
    assert evaluate_delivery(DELIVERY_CONDITIONS["high_delivery"], [price(59.99)])["status"] == "NO_MATCH"
    assert evaluate_delivery(DELIVERY_CONDITIONS["low_delivery"], [price(None, 1_000)])["status"] == "DATA_REQUIRED"
    assert evaluate_delivery(DELIVERY_CONDITIONS["low_delivery"], [price(0, 0)])["status"] == "DATA_REQUIRED"
