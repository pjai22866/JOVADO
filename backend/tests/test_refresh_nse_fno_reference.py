import csv
import io
import zipfile
from datetime import date
from decimal import Decimal

import pytest

from app.engines.data.jobs import refresh_nse_fno_reference as job

DAY = date(2026, 10, 26)
FIELDS = ["TradDt", "BizDt", "Sgmt", "Src", "FinInstrmTp", "TckrSymb", "XpryDt", "StrkPric", "OptnTp", "ClsPric", "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol"]


def archive(rows=None):
    rows = rows or [record(kind) for kind in ("STF", "IDF", "STO", "IDO")]
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr("BhavCopy_NSE_FO_0_0_0_20261026_F_0000.csv", stream.getvalue())
    return packed.getvalue()


def record(kind="STF", **patch):
    return dict(TradDt=DAY.isoformat(), BizDt=DAY.isoformat(), Sgmt="FO", Src="NSE",
        FinInstrmTp=kind, TckrSymb="RELIANCE" if kind.startswith("ST") else "NIFTY",
        XpryDt="2026-10-27", StrkPric="" if kind in job.FUTURES else "100",
        OptnTp="" if kind in job.FUTURES else "CE", ClsPric="99.25", OpnIntrst="1000",
        ChngInOpnIntrst="-25", TtlTradgVol="7", **patch)


@pytest.fixture(autouse=True)
def small_fixture(monkeypatch):
    monkeypatch.setattr(job, "MINIMUM_ROWS", 4)
    monkeypatch.setattr(job, "MINIMUM_STOCK_FUTURES_SYMBOLS", 1)


def test_full_file_retains_options_and_futures_null_strikes():
    rows = job.parse_nse_fno_zip(archive(), DAY)
    assert {r["instrument"] for r in rows} == {"STF", "IDF", "STO", "IDO"}
    assert rows[0]["strike"] is None and rows[0]["option_type"] == "XX"
    assert rows[2]["strike"] == Decimal("100")
    assert rows[2]["option_type"] == "CE"
    assert rows[0]["chg_oi"] == -25 and rows[0]["volume"] == 7


@pytest.mark.parametrize("patch", [
    {"TradDt": "2026-10-23"}, {"BizDt": "2026-10-23"},
    {"Sgmt": "CM"}, {"Src": "OTHER"}, {"OpnIntrst": "NaN"},
    {"OpnIntrst": "-1"}, {"TtlTradgVol": "1.5"}, {"TtlTradgVol": "Infinity"},
    {"ChngInOpnIntrst": "NaN"}, {"ClsPric": "0"}, {"XpryDt": "2026-10-23"},
    {"StrkPric": "100"}, {"OptnTp": "CE"}, {"FinInstrmTp": "OTHER"},
])
def test_invalid_file_cannot_silently_drop_bad_rows(patch):
    bad = record(); bad.update(patch)
    with pytest.raises(job.NseFnoValidationError):
        job.parse_nse_fno_zip(archive([bad] + [record(k) for k in ("IDF", "STO", "IDO")]), DAY)


def test_zero_close_and_zero_oi_options_are_valid_but_invalid_option_type_is_not():
    option = record("STO"); option.update(ClsPric="0", OpnIntrst="0")
    rows = [record("STF"), record("IDF"), option, record("IDO")]
    assert job.parse_nse_fno_zip(archive(rows), DAY)[2]["close"] == 0
    option["OptnTp"] = "XX"
    with pytest.raises(job.NseFnoValidationError, match="option"):
        job.parse_nse_fno_zip(archive(rows), DAY)


def test_duplicate_contract_and_futures_only_file_are_rejected():
    with pytest.raises(job.NseFnoValidationError, match="Duplicate"):
        job.parse_nse_fno_zip(archive([record("STF")] * 4), DAY)
    with pytest.raises(job.NseFnoValidationError, match="coverage"):
        job.parse_nse_fno_zip(archive([record("STF"), record("IDF")]), DAY)


def test_zip_content_size_and_bad_zip_are_rejected(monkeypatch):
    with pytest.raises(job.NseFnoValidationError):
        job.parse_nse_fno_zip(b"not a zip", DAY)
    monkeypatch.setattr(job, "MAX_EXPANDED_BYTES", 5)
    with pytest.raises(job.NseFnoValidationError, match="large"):
        job.parse_nse_fno_zip(archive(), DAY)


def test_prior_row_or_symbol_coverage_drop_is_rejected():
    rows = job.parse_nse_fno_zip(archive(), DAY)
    with pytest.raises(job.NseFnoValidationError, match="row coverage"):
        job.validate_reference_coverage(rows, prior_count=10)
    with pytest.raises(job.NseFnoValidationError, match="symbol coverage"):
        job.validate_reference_coverage(rows, prior_symbols={"RELIANCE", "TCS"})
    job.validate_reference_coverage(rows, prior_count=5, prior_symbols={"RELIANCE"})


def test_failed_validation_does_not_write_or_advance_any_watermark(monkeypatch, tmp_path):
    source = tmp_path / "bad.zip"; source.write_bytes(archive())
    monkeypatch.setattr(job, "latest_completed_market_date", lambda: (DAY, None))
    monkeypatch.setattr(job, "_previous_coverage", lambda day: (100, {"RELIANCE"}))
    writes = []
    monkeypatch.setattr(job, "promote_nse_fno_rows", lambda rows: writes.extend(rows))
    result = job.refresh_nse_fno_reference(DAY, source_path=source)
    assert result["status"] == "UNAVAILABLE"
    assert "coverage" in result["reason"] and writes == []


def test_import_from_verified_local_download_is_complete_and_archived(monkeypatch, tmp_path):
    source = tmp_path / "download.zip"; source.write_bytes(archive())
    monkeypatch.setenv("JOVADO_NSE_FNO_ARCHIVE_DIR", str(tmp_path / "audit"))
    monkeypatch.setattr(job, "latest_completed_market_date", lambda: (DAY, None))
    monkeypatch.setattr(job, "_previous_coverage", lambda day: (4, {"RELIANCE"}))
    writes = []
    monkeypatch.setattr(job, "promote_nse_fno_rows", lambda rows: writes.extend(rows))
    monkeypatch.setattr(job, "download_nse_fno_zip", lambda day: pytest.fail("Cached verified source must avoid network"))
    result = job.refresh_nse_fno_reference(DAY, source_path=source)
    assert result["status"] == "COMPLETED" and len(writes) == 4
    assert result["instruments"] == {"STF": 1, "IDF": 1, "STO": 1, "IDO": 1}
    assert result["raw_archive"]["status"] == "SAVED"
    assert len(result["raw_archive"]["sha256"]) == 64
    assert not list((tmp_path / "audit").glob("*.tmp"))


def test_corrupt_internal_cache_gets_one_official_replacement(monkeypatch, tmp_path):
    monkeypatch.setenv("JOVADO_NSE_FNO_ARCHIVE_DIR", str(tmp_path))
    job._archive_path(DAY).write_bytes(b"damaged cache")
    monkeypatch.setattr(job, "latest_completed_market_date", lambda: (DAY, None))
    monkeypatch.setattr(job, "_previous_coverage", lambda day: (4, {"RELIANCE"}))
    calls = []
    monkeypatch.setattr(job, "download_nse_fno_zip", lambda day: calls.append(day) or archive())
    monkeypatch.setattr(job, "promote_nse_fno_rows", lambda rows: None)
    assert job.refresh_nse_fno_reference(DAY)["status"] == "COMPLETED"
    assert calls == [DAY]
    assert job.parse_nse_fno_zip(job._archive_path(DAY).read_bytes(), DAY)


def test_archive_problem_does_not_discard_valid_reference(monkeypatch, tmp_path):
    source = tmp_path / "download.zip"; source.write_bytes(archive())
    blocker = tmp_path / "not-directory"; blocker.write_text("blocker")
    monkeypatch.setenv("JOVADO_NSE_FNO_ARCHIVE_DIR", str(blocker / "audit"))
    monkeypatch.setattr(job, "latest_completed_market_date", lambda: (DAY, None))
    monkeypatch.setattr(job, "_previous_coverage", lambda day: (4, {"RELIANCE"}))
    writes = []
    monkeypatch.setattr(job, "promote_nse_fno_rows", lambda rows: writes.extend(rows))
    result = job.refresh_nse_fno_reference(DAY, source_path=source)
    assert result["status"] == "COMPLETED" and len(writes) == 4
    assert result["raw_archive"]["status"] == "UNAVAILABLE"


@pytest.mark.parametrize("requested", [date(2026, 10, 27), date(2026, 10, 25)])
def test_future_or_non_session_import_is_refused_without_downloading(monkeypatch, requested):
    monkeypatch.setattr(job, "latest_completed_market_date", lambda: (DAY, None))
    monkeypatch.setattr(job, "download_nse_fno_zip", lambda day: pytest.fail("Must not download invalid session"))
    assert job.refresh_nse_fno_reference(requested)["status"] == "UNAVAILABLE"


def test_chunks_share_one_transaction_and_rollback_on_late_failure(monkeypatch):
    events = []
    class Connection:
        def __enter__(self): events.append("begin"); return self
        def __exit__(self, kind, value, tb): events.append("rollback" if kind else "commit")
        def execute(self, statement):
            events.append("execute")
            if events.count("execute") == 2: raise RuntimeError("second chunk failed")
    class Engine:
        def begin(self): return Connection()
    monkeypatch.setattr(job, "engine", Engine())
    row = job.parse_nse_fno_zip(archive(), DAY)[0]
    with pytest.raises(RuntimeError, match="second chunk"):
        job.promote_nse_fno_rows([row] * 2001)
    assert events == ["begin", "execute", "execute", "rollback"]
