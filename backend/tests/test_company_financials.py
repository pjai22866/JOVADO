from types import SimpleNamespace

import pandas as pd

from app.engines.research.company_financials import statement_view, _cached_financials


def test_statements_keep_real_zero_and_missing_separate_and_exclude_future_periods():
    frame = pd.DataFrame({pd.Timestamp("2026-06-30"): [0, float("nan"), 2.5], pd.Timestamp("2027-06-30"): [999, 888, 5]}, index=["Total Revenue", "Net Income", "Diluted EPS"])
    view = statement_view(frame, currency="INR", today="2026-10-28")
    assert view["periods"] == ["2026-06-30"]
    assert view["rows"] == [{"label": "Total Revenue", "values": [0.0]}, {"label": "Diluted EPS", "values": [2.5]}]
    assert view["currency"] == "INR"


def test_foreign_or_wrong_equity_identity_never_enters_financials(monkeypatch):
    import yfinance
    monkeypatch.setattr(yfinance, "Ticker", lambda symbol: SimpleNamespace(get_info=lambda: {"symbol": "OTHER.NS", "exchange": "NSI", "quoteType": "EQUITY"}))
    _cached_financials.cache_clear()
    result = _cached_financials("DEEDEV", 1)
    assert result["status"] == "UNAVAILABLE"
    assert result["statements"] == {}
    assert "identity" in result["reason"]


def test_partial_provider_statements_remain_usable_and_keep_source_currency(monkeypatch):
    import yfinance
    frame = pd.DataFrame({pd.Timestamp("2025-03-31"): [123456789, 1.25]}, index=["Total Revenue", "Diluted EPS"])
    class Ticker:
        financials = frame
        quarterly_financials = pd.DataFrame()
        balance_sheet = pd.DataFrame()
        quarterly_balance_sheet = pd.DataFrame()
        cashflow = pd.DataFrame()
        quarterly_cashflow = pd.DataFrame()
        def get_info(self):
            return {"symbol": "DEEDEV.NS", "exchange": "NSI", "quoteType": "EQUITY", "financialCurrency": "INR"}
    monkeypatch.setattr(yfinance, "Ticker", lambda symbol: Ticker())
    _cached_financials.cache_clear()
    result = _cached_financials("DEEDEV", 2)
    assert result["status"] == "PARTIAL"
    assert result["statements"]["annual_income"]["rows"][1]["values"] == [1.25]
    assert result["statements"]["quarterly_income"]["status"] == "UNAVAILABLE"
    assert "not inferred" in result["basis"]
    _cached_financials.cache_clear()
