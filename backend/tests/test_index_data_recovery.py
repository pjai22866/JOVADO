from datetime import date, datetime

from app.engines.data.jobs.repair_index_data_gaps import validated_candle
from app.engines.data.jobs import refresh_nse_eod_prices as nse


def test_reit_series_is_accepted_without_fabricating_missing_delivery(monkeypatch):
    monkeypatch.setattr(nse, "MINIMUM_ACCEPTED_ROWS", 1)
    rows = nse.parse_nse_eod_csv("SYMBOL,SERIES,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,CLOSE_PRICE,TTL_TRD_QNTY,DELIV_PER\nEMBASSY,RR,100,110,90,105,500,-\n")
    assert len(rows) == 1 and rows[0].symbol == "EMBASSY"
    assert rows[0].deliv_pct is None


def test_recovery_candle_requires_completed_valid_session():
    row = {"ts": datetime(2026, 10, 21), "open": 100, "high": 110, "low": 90, "close": 105, "volume": 500}
    assert validated_candle("TEST", row, date(2026, 10, 21))["deliv_pct"] is None
    assert validated_candle("TEST", row, date(2026, 10, 19)) is None
    assert validated_candle("TEST", {**row, "high": 95}, date(2026, 10, 21)) is None
    assert validated_candle("TEST", {**row, "ts": datetime(2026, 10, 20)}, date(2026, 10, 21)) is None
    assert validated_candle("TEST", {**row, "close": float("nan")}, date(2026, 10, 21)) is None
