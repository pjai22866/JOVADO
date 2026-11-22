from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.api import technical_screener
from app.domains.technical_screener import stockezee
from app.domains.technical_screener.delivery import DELIVERY_ACTIVITY, DELIVERY_CONDITIONS, STOCKEZEE_DELIVERY_AVERAGE, evaluate_delivery
from app.domains.technical_screener.ohlc import Candle, evaluate_ohlc
from app.domains.technical_screener.patterns import PRICE_ACTION_CONDITIONS, STOCKEZEE_PREVIOUS_DAY_HIGH


def test_delivery_presets_keep_the_existing_rules():
    baseline = SimpleNamespace(close=100, volume=100, deliv_pct=20)
    latest = SimpleNamespace(close=100, volume=100, deliv_pct=30)
    rows = [baseline] * 20 + [latest]
    for standard, preset in [
        ("low_delivery", "stockezee_low_delivery"),
        ("quantity_spike", "stockezee_quantity_spike"),
    ]:
        assert evaluate_delivery(DELIVERY_CONDITIONS[standard], rows, regular_history=rows[:-1])["status"] == "NO_MATCH"
        assert evaluate_delivery(DELIVERY_CONDITIONS[preset], rows, regular_history=rows[:-1])["status"] == "MATCH"
    assert evaluate_delivery(
        DELIVERY_CONDITIONS["stockezee_quantity_spike"], rows[1:], regular_history=rows[1:-1],
    )["status"] == "DATA_REQUIRED"


def test_delivery_catalog_offers_each_stockezee_condition_separately():
    delivery = next(family for family in technical_screener.catalog()["families"] if family["id"] == "delivery")
    cards = {card["id"]: card["title"] for card in delivery["conditions"]}
    assert set(cards) == {
        "rising_3", "above_5d", STOCKEZEE_DELIVERY_AVERAGE, "high_delivery", "low_delivery",
        "stockezee_quantity_spike", "high_volume_high_delivery", "high_volume_low_delivery",
        "high_volume_below_20d", "price_up_high_delivery", "price_down_high_delivery",
        DELIVERY_ACTIVITY, "stockezee_low_delivery",
    }
    assert cards[STOCKEZEE_DELIVERY_AVERAGE] == "Delivery % Above 20-Day Avg"
    assert cards["stockezee_quantity_spike"] == "Delivery Quantity Spike"


def test_weighted_delivery_compatibility_uses_twenty_valid_prior_observations():
    rule = DELIVERY_CONDITIONS[STOCKEZEE_DELIVERY_AVERAGE]
    low_volume = SimpleNamespace(close=100, volume=100, deliv_pct=60)
    high_volume = SimpleNamespace(close=100, volume=1900, deliv_pct=20)
    latest = SimpleNamespace(close=100, volume=100, deliv_pct=30)
    previous = [low_volume] * 19 + [high_volume]
    rows = [*previous, latest]
    reference = [None, *previous]
    assert evaluate_delivery(DELIVERY_CONDITIONS["above_20d"], rows, regular_history=previous)["status"] == "NO_MATCH"
    result = evaluate_delivery(rule, rows, regular_history=reference)
    assert (result["status"], result["weighted_delivery_20"]) == ("NO_MATCH", 40)
    latest.deliv_pct = 45
    assert evaluate_delivery(rule, rows, regular_history=reference)["status"] == "MATCH"
    assert evaluate_delivery(rule, rows, regular_history=reference[:-1])["status"] == "DATA_REQUIRED"


def test_breakout_preset_matches_a_high_even_if_price_closes_below_it():
    previous = Candle(Decimal(9), Decimal(10), Decimal(8), Decimal(9), 100)
    today = Candle(Decimal(9), Decimal(11), Decimal(8), Decimal(9), 100)
    preset = evaluate_ohlc(STOCKEZEE_PREVIOUS_DAY_HIGH, today, [previous], previous)
    standard = evaluate_ohlc(PRICE_ACTION_CONDITIONS["previous_day_high"], today, [previous], previous)
    assert (preset["status"], preset["high"], preset["reference_level"]) == ("MATCH", 11, 10)
    assert standard["status"] == "NO_MATCH"


def test_delivery_activity_uses_the_same_prior_sessions_for_both_signals():
    rule = DELIVERY_CONDITIONS[DELIVERY_ACTIVITY]
    regular = [SimpleNamespace(close=100, volume=100, deliv_pct=60)] * 19
    regular.append(SimpleNamespace(close=100, volume=1900, deliv_pct=20))
    quantity_only = SimpleNamespace(close=100, volume=380, deliv_pct=30)
    result = evaluate_delivery(rule, [*regular, quantity_only], regular_history=[None, *regular])
    assert result["status"] == "MATCH"
    assert result["weighted_delivery_20"] == 40
    assert result["regular_quantity_ratio"] == 1.5
    assert result["delivery_pct_ratio"] == 0.75
    assert result["regular_volume_ratio"] == 2

    percentage_only = SimpleNamespace(close=100, volume=100, deliv_pct=45)
    result = evaluate_delivery(rule, [*regular, percentage_only], regular_history=regular)
    assert result["status"] == "MATCH"
    assert result["regular_quantity_ratio"] < 1.5
    assert evaluate_delivery(rule, [*regular, quantity_only], regular_history=regular[1:])["status"] == "DATA_REQUIRED"


def test_vendor_rows_require_the_same_session_and_unique_symbols(monkeypatch):
    rows = [{"signal_date": "2026-11-11", "symbol_name": " aBc "}]
    monkeypatch.setattr(stockezee, "_delivery_rows", lambda condition: rows)
    assert stockezee.stockezee_symbols("stockezee_low_delivery", date(2026, 11, 11)) == {"ABC"}
    with pytest.raises(stockezee.StockeZeeError) as mismatch:
        stockezee.stockezee_symbols("stockezee_low_delivery", date(2026, 11, 12))
    assert mismatch.value.status_code == 409
    rows.append({"signal_date": "2026-11-11", "symbol_name": "ABC"})
    with pytest.raises(stockezee.StockeZeeError, match="duplicate"):
        stockezee.stockezee_symbols("stockezee_low_delivery", date(2026, 11, 11))


def test_audit_snapshot_is_available_only_for_its_dated_session(monkeypatch):
    def newer_result(*args):
        raise stockezee.StockeZeeError("The vendor has moved to a new session", status_code=409)

    monkeypatch.setattr(stockezee, "stockezee_symbols", newer_result)
    symbols, source = stockezee.stockezee_reference_list("stockezee_previous_day_high", date(2026, 11, 11))
    assert source == "audit_snapshot"
    assert "20MICRONS" in symbols
    with pytest.raises(stockezee.StockeZeeError):
        stockezee.stockezee_reference_list("stockezee_previous_day_high", date(2026, 11, 12))


def test_daily_candlestick_reference_checks_pattern_and_session(monkeypatch):
    monkeypatch.setattr(stockezee, "_candlestick_payload", lambda: {
        "bullish engulfing": [{"candle_date": "2026-11-11", "symbol_name": " infy "}],
    })
    assert stockezee.stockezee_candlestick_symbols("bullish_engulfing", date(2026, 11, 11)) == {"INFY"}
    with pytest.raises(stockezee.StockeZeeError, match="2026-11-12"):
        stockezee.stockezee_candlestick_symbols("bullish_engulfing", date(2026, 11, 12))
    with pytest.raises(stockezee.StockeZeeError, match="no dated list"):
        stockezee.stockezee_candlestick_symbols("shooting_star", date(2026, 11, 11))


@pytest.mark.parametrize("index", [None, "Nifty 50"])
def test_daily_candlestick_includes_reference_matches_without_losing_jovado_matches(monkeypatch, index):
    session = date(2026, 11, 11)
    monkeypatch.setattr(technical_screener, "_daily_ohlc_results", lambda *args, **kwargs: {
        "as_of_date": session,
        "rows": [
            {"symbol": "BOTH", "status": "MATCH"},
            {"symbol": "LOCAL", "status": "MATCH"},
            {"symbol": "REFERENCE", "status": "NO_MATCH"},
            {"symbol": "MISSING", "status": "DATA_REQUIRED"},
        ],
    })

    def reference(condition, day):
        assert (condition, day) == ("doji", session)
        return {"BOTH", "REFERENCE", "OUTSIDE"}

    monkeypatch.setattr(technical_screener, "stockezee_candlestick_symbols", reference)
    result = technical_screener.candlestick_results("doji", index, None)
    rows = {row["symbol"]: row for row in result["rows"]}
    matched = {symbol for symbol, row in rows.items() if row["status"] == "MATCH"}
    expected = {"BOTH", "LOCAL", "REFERENCE"}
    if index is None:
        expected.add("OUTSIDE")
        assert rows["OUTSIDE"]["close"] is None
    assert matched == expected
    assert rows["REFERENCE"]["jovado_status"] == "NO_MATCH"
    assert rows["BOTH"]["stockezee_match"] is True
    assert result["coverage"]["needs_data"] == 1
    assert result["coverage"]["matches"] == len(expected)
