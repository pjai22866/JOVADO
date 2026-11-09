import pytest

from app.engines.data.jobs import refresh_nse_symbols as nse_symbols
from app.engines.data.jobs.refresh_nse_symbols import NseSymbolValidationError, parse_nse_symbol_csv


def test_parse_nse_symbol_csv_preserves_current_reference_fields():
    content = "\n".join([
        "SYMBOL,NAME OF COMPANY,SERIES,DATE OF LISTING",
        "RELIANCE,Reliance Industries Limited,EQ,29-NOV-1995",
    ] + [f"TEST{index},Test {index},EQ,01-JAN-2020" for index in range(1, 201)])

    rows = parse_nse_symbol_csv(content)

    assert rows[0].symbol == "RELIANCE"
    assert rows[0].name == "Reliance Industries Limited"
    assert rows[0].series == "EQ"
    assert rows[0].listed.isoformat() == "1995-11-29"


def test_parse_nse_symbol_csv_rejects_duplicate_symbol():
    content = "\n".join([
        "SYMBOL,NAME OF COMPANY,SERIES,DATE OF LISTING",
        "RELIANCE,Reliance Industries Limited,EQ,29-NOV-1995",
        "RELIANCE,Reliance Industries Limited,EQ,29-NOV-1995",
    ] + [f"TEST{index},Test {index},EQ,01-JAN-2020" for index in range(1, 201)])

    with pytest.raises(NseSymbolValidationError, match="duplicate symbol"):
        parse_nse_symbol_csv(content)


def test_symbol_master_uses_the_official_nse_equity_list_by_default(monkeypatch):
    monkeypatch.delenv("JOVADO_NSE_SYMBOLS_URL", raising=False)

    assert nse_symbols.DEFAULT_URL == "https://archives.nseindia.com/content/equities/EQUITY_L.csv"


def test_parse_sme_reference_listing_date_and_series(monkeypatch):
    monkeypatch.setattr(nse_symbols, "MINIMUM_ACCEPTED_ROWS", 1)

    rows = parse_nse_symbol_csv(
        "SYMBOL,NAME_OF_COMPANY,SERIES,DATE_OF_LISTING,ISIN_NUMBER,\n"
        "PERFECT,Perfect Infraengineers Limited,SZ,20-Nov-15,INE925S01012,\n"
    )

    assert rows[0].name == "Perfect Infraengineers Limited"
    assert rows[0].series == "SZ"
    assert rows[0].listed.isoformat() == "2015-11-20"


def test_retirement_preserves_reused_and_ambiguous_tickers():
    from datetime import date

    changes = """OLD SYMBOL,NEW SYMBOL,EFFECTIVE DATE
OLD,ACTIVE,01-NOV-2026
REUSED,ACTIVE,01-NOV-2026
AMBIGUOUS,ACTIVE,01-NOV-2026
AMBIGUOUS,ANOTHER,02-NOV-2026
FUTURE,ACTIVE,20-NOV-2026
UNVERIFIED,UNKNOWN,01-NOV-2026
"""
    assert nse_symbols._retirements(
        changes, {"ACTIVE", "ANOTHER", "REUSED"}, date(2026, 11, 9),
    ) == {"OLD": date(2026, 11, 1)}
