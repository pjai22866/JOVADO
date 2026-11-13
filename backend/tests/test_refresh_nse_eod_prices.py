from datetime import date

import pytest

from app.engines.data.jobs import refresh_nse_eod_prices as nse_eod


def _csv(rows: list[str]) -> str:
    return "SYMBOL,SERIES,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,CLOSE_PRICE,TTL_TRD_QNTY,DELIV_PER\n" + "\n".join(rows)


def test_parser_normalizes_valid_cash_rows_and_skips_non_cash_series(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(nse_eod, "MINIMUM_ACCEPTED_ROWS", 2)
    rows = nse_eod.parse_nse_eod_csv(_csv([
        "RELIANCE,EQ,100,110,95,105,100000,55.4",
        "TCS,BE,200,210,195,205,200000,40",
        "PERFECT,SZ,100,110,95,105,6000,-",
        "NIFTY,FUT,10,11,9,10,100,10",
    ]))

    assert [row.symbol for row in rows] == ["RELIANCE", "TCS", "PERFECT"]
    assert str(rows[0].deliv_pct) == "55.4"


def test_parser_refuses_duplicate_symbols(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(nse_eod, "MINIMUM_ACCEPTED_ROWS", 2)
    with pytest.raises(nse_eod.NseEodValidationError, match="duplicate"):
        nse_eod.parse_nse_eod_csv(_csv([
            "RELIANCE,EQ,100,110,95,105,100000,55.4",
            "RELIANCE,EQ,100,110,95,105,100000,55.4",
        ]))


def test_parser_preserves_published_quantity_and_rejects_impossible_quantity(monkeypatch):
    monkeypatch.setattr(nse_eod, "MINIMUM_ACCEPTED_ROWS", 1)
    csv = (
        "SYMBOL,SERIES,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,CLOSE_PRICE,TTL_TRD_QNTY,DELIV_PER,DELIV_QTY\n"
        "RELIANCE,EQ,100,110,95,105,12000,100.00,12000\n"
        "BAD,EQ,100,110,95,105,12000,100.00,12001\n"
    )
    rows = nse_eod.parse_nse_eod_csv(csv)
    assert [(row.symbol, row.deliv_qty) for row in rows] == [("RELIANCE", 12000)]


def test_parser_refuses_tiny_or_invalid_file(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(nse_eod, "MINIMUM_ACCEPTED_ROWS", 2)
    with pytest.raises(nse_eod.NseEodValidationError, match="usable cash rows"):
        nse_eod.parse_nse_eod_csv(_csv([
            "RELIANCE,EQ,100,90,95,105,100000,55.4",
        ]))


def test_default_download_url_matches_the_proven_legacy_nse_archive(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("JOVADO_NSE_EOD_URL_TEMPLATE", raising=False)

    assert nse_eod._nse_url(date(2026, 10, 16)).endswith("/products/content/sec_bhavdata_full_16102026.csv")


def test_verified_raw_archive_keeps_one_atomic_audit_copy(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("JOVADO_NSE_ARCHIVE_DIR", str(tmp_path))

    result = nse_eod._archive_verified_raw(date(2026, 10, 16), "SYMBOL,CLOSE\nRELIANCE,100\n")

    saved = tmp_path / "nse-full-bhavcopy-2026-10-16.csv"
    assert saved.read_text() == "SYMBOL,CLOSE\nRELIANCE,100\n"
    assert result["path"] == str(saved)
    assert len(result["sha256"]) == 64
    assert not list(tmp_path.glob("*.tmp"))


def test_catchup_retries_missing_market_sessions_without_redownloading_present_ones(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from unittest.mock import Mock

    nov = [date(2026, 11, n) for n in (5, 6, 8, 9)]
    monkeypatch.setattr(nse_eod, "_verified_sessions",
                        lambda year: [SimpleNamespace(trading_date=day) for day in nov] if year == 2026 else [])
    db = SimpleNamespace(scalars=lambda _query: [nov[1]])
    monkeypatch.setattr(nse_eod, "SessionLocal", lambda: nullcontext(db))
    refresh = Mock(return_value={"status": "COMPLETED"})
    monkeypatch.setattr(nse_eod, "refresh_nse_eod_prices", refresh)

    assert nse_eod.recover_missing_eod_sessions(nov[-1], batch_size=1) == {
        "checked": 3, "recovered": [nov[2]], "pending": [nov[0]],
    }
    refresh.assert_called_once_with(nov[2])
