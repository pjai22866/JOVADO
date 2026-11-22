from types import SimpleNamespace

import pytest

from app.api.technical_screener import _include_delivery_references
from app.domains.technical_screener.delivery import DELIVERY_CONDITIONS, evaluate_delivery, regular_delivery_metrics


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
    ("high_volume_low_delivery", [price()] * 20, price(30, 150)),
    ("high_volume_below_20d", [price()] * 20, price(39, 150)),
    ("price_up_high_delivery", [price()], price(60, close=101)),
    ("price_down_high_delivery", [price()], price(60, close=99)),
])
def test_each_reference_condition_matches(rule, prior, latest):
    assert evaluate_delivery(DELIVERY_CONDITIONS[rule], [*prior, latest], regular_history=prior)["status"] == "MATCH"


def test_volume_and_delivery_filter_uses_the_weighted_regular_session_baseline():
    prior = [price(60)] * 19 + [price(20, 1900)]
    rule = DELIVERY_CONDITIONS["high_volume_below_20d"]
    latest = price(45, 400)
    result = evaluate_delivery(rule, [*prior, latest], regular_history=prior)
    assert result["avg_delivery_20"] == 40
    assert result["weighted_delivery_20"] == 40
    assert result["status"] == "NO_MATCH"
    assert evaluate_delivery(rule, [*prior, latest], regular_history=prior[1:])["status"] == "DATA_REQUIRED"


def test_missing_session_is_not_skipped_or_made_zero():
    rows = [price()] * 20 + [price(80)]
    rows[3] = None
    result = evaluate_delivery(DELIVERY_CONDITIONS["quantity_spike"], rows)
    assert result["status"] == "DATA_REQUIRED"
    assert result["quantity_ratio"] is None
    assert result["delivery_quantity"] == 80


def test_averages_exclude_latest_and_equality_is_not_rising():
    rows = [price(40)] * 20 + [price(41)]
    result = evaluate_delivery(DELIVERY_CONDITIONS["above_20d"], rows, regular_history=rows[:-1])
    assert result["avg_delivery_20"] == 40
    assert result["status"] == "MATCH"
    rows = [price(30), price(40), price(40), price(50)]
    assert evaluate_delivery(DELIVERY_CONDITIONS["rising_3"], rows, regular_history=rows[:-1])["status"] == "NO_MATCH"


def test_rising_requires_three_consecutive_regular_sessions():
    rule = DELIVERY_CONDITIONS["rising_3"]
    prior = [price(40), price(45)]
    rows = [prior[0], price(90), prior[1], price(50)]
    result = evaluate_delivery(rule, rows, regular_history=prior)
    assert result["status"] == "MATCH"
    assert result["recent_delivery"] == [40, 45, 50]
    assert evaluate_delivery(rule, rows, regular_history=[*prior, None])["status"] == "DATA_REQUIRED"
    assert evaluate_delivery(rule, rows, regular_history=prior, regular_signal_session=False)["status"] == "DATA_REQUIRED"


def test_high_volume_low_delivery_requires_both_thresholds():
    rule = DELIVERY_CONDITIONS["high_volume_low_delivery"]
    prior = [price()] * 20
    for latest in (price(30.01, 150), price(30, 149)):
        assert evaluate_delivery(rule, [*prior, latest], regular_history=prior)["status"] == "NO_MATCH"
    assert evaluate_delivery(DELIVERY_CONDITIONS["low_delivery"], [price(30)])["status"] == "NO_MATCH"


def test_high_and_low_do_not_require_a_baseline_or_infer_from_volume():
    assert evaluate_delivery(DELIVERY_CONDITIONS["high_delivery"], [price(59.99)])["status"] == "NO_MATCH"
    assert evaluate_delivery(DELIVERY_CONDITIONS["low_delivery"], [price(None, 1_000)])["status"] == "DATA_REQUIRED"
    assert evaluate_delivery(DELIVERY_CONDITIONS["low_delivery"], [price(0, 0)])["status"] == "DATA_REQUIRED"


def test_short_weighted_windows_exclude_signal_session_and_require_their_own_history():
    prior = [price(20)] * 10 + [price(80)] * 4 + [None, price(20, 600)]
    latest = price(45, 3000)
    metrics = regular_delivery_metrics(latest, prior)
    assert metrics["weighted_delivery_5"] is None
    assert metrics["weighted_delivery_15"] is None
    assert metrics["weighted_delivery_20"] is None
    assert metrics["regular_delivery_observations"] == 15
    rule = DELIVERY_CONDITIONS["above_5d"]
    assert evaluate_delivery(rule, [*prior, latest], regular_history=prior)["status"] == "DATA_REQUIRED"
    assert evaluate_delivery(rule, [latest], regular_history=prior[-4:])["status"] == "DATA_REQUIRED"


def test_official_quantity_controls_the_exact_shortlist_threshold():
    prior = [price(99.99, 8000) for _ in range(20)]
    prior[0].deliv_qty = 8000
    latest = price(99.98, 12000)
    latest.deliv_qty = 12000
    assert regular_delivery_metrics(latest, prior)["official_prior_delivery_observations"] == 1
    for row in prior:
        row.deliv_qty = 8000
    metrics = regular_delivery_metrics(latest, prior)
    assert metrics["regular_quantity_ratio"] == 1.5
    assert metrics["weighted_delivery_20"] == 100
    assert metrics["session_delivery_quantity_source"] == "NSE"


@pytest.mark.parametrize("all_stocks", [True, False])
def test_delivery_references_preserve_local_coverage_and_missing_reason(all_stocks):
    coverage = {"total": 2, "evaluated": 1, "needs_data": 1, "matches": 1}
    result = _include_delivery_references(
        {"coverage": coverage, "rows": [
            {"symbol": "LOCAL", "status": "MATCH", "reason": None},
            {"symbol": "MISSING", "status": "DATA_REQUIRED", "reason": "Missing history."},
        ]},
        {"MISSING"}, {"EXTERNAL"}, all_stocks=all_stocks,
    )
    assert result["local_coverage"] == coverage
    assert result["coverage"]["matches"] == (3 if all_stocks else 2)
    rows = {row["symbol"]: row for row in result["rows"]}
    assert rows["MISSING"]["jovado_status"] == "DATA_REQUIRED"
    assert rows["MISSING"]["reason"] == "Missing history."
    assert rows["MISSING"]["stockezee_percentage_match"] is True
    assert ("EXTERNAL" in rows) == all_stocks
    if all_stocks:
        assert rows["EXTERNAL"]["outside_jovado_universe"] is True
