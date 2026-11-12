from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.domains.technical_screener import stockezee
from app.domains.technical_screener.delivery import DELIVERY_CONDITIONS, evaluate_delivery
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
        assert evaluate_delivery(DELIVERY_CONDITIONS[standard], rows)["status"] == "NO_MATCH"
        assert evaluate_delivery(DELIVERY_CONDITIONS[preset], rows)["status"] == "MATCH"
    assert evaluate_delivery(DELIVERY_CONDITIONS["stockezee_quantity_spike"], rows[1:])["status"] == "DATA_REQUIRED"


def test_breakout_preset_matches_a_high_even_if_price_closes_below_it():
    previous = Candle(Decimal(9), Decimal(10), Decimal(8), Decimal(9), 100)
    today = Candle(Decimal(9), Decimal(11), Decimal(8), Decimal(9), 100)
    preset = evaluate_ohlc(STOCKEZEE_PREVIOUS_DAY_HIGH, today, [previous], previous)
    standard = evaluate_ohlc(PRICE_ACTION_CONDITIONS["previous_day_high"], today, [previous], previous)
    assert (preset["status"], preset["high"], preset["reference_level"]) == ("MATCH", 11, 10)
    assert standard["status"] == "NO_MATCH"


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
