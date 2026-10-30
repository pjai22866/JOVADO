from datetime import date
from datetime import datetime, timezone
from types import SimpleNamespace
import hashlib

from app.services import data_health


def test_backup_status_reports_one_recovery_point(tmp_path, monkeypatch):
    monkeypatch.setenv("JOVADO_BACKUP_DIR", str(tmp_path))
    backup = tmp_path / "jovado-2026-10-19-184500.dump"
    backup.write_bytes(b"postgres backup")
    (tmp_path / "last-known-good.dump").symlink_to(backup.name)

    status = data_health._backup_status()

    assert status["status"] == "READY"
    assert status["latest"] == backup.name
    assert status["count"] == 1
    assert status["last_known_good"] is True


def test_archive_status_requires_a_saved_file(tmp_path):
    missing = data_health._archive_status({"nse_eod": {"raw_archive": {"path": str(tmp_path / "missing.csv")}}})
    assert missing["status"] == "UNAVAILABLE"

    saved = tmp_path / "nse.csv"
    saved.write_text("verified")
    digest = hashlib.sha256(saved.read_bytes()).hexdigest()
    ready = data_health._archive_status({"nse_eod": {"raw_archive": {"path": str(saved), "sha256": digest}}})
    assert ready["status"] == "READY"
    assert ready["sha256"] == digest
    saved.write_text("changed")
    damaged = data_health._archive_status({"nse_eod": {"raw_archive": {"path": str(saved), "sha256": digest}}})
    assert damaged['status'] == 'UNAVAILABLE'
    assert 'checksum' in damaged['reason']


def test_history_and_alignment_helpers_keep_same_day_comparisons_honest():
    assert data_health._years_between(date(2019, 8, 23), date(2026, 10, 16)) == 7.1
    assert data_health._history_band(date(2026, 1, 1), date(2026, 10, 16)) == "under_1y"
    assert data_health._history_band(date(2020, 1, 1), date(2026, 10, 16)) == "5_to_7y"
    assert data_health._date_alignment_status(date(2026, 10, 16), date(2026, 10, 16))[0] == "PASS"
    future_status, future_detail = data_health._date_alignment_status(date(2026, 10, 16), date(2026, 10, 19))
    assert future_status == "REVIEW"
    assert "Ahead" in future_detail


def test_output_gates_and_acquisition_plan_do_not_treat_monthly_data_as_daily_gcd_data():
    readiness = data_health._output_readiness(
        cash_ready=True,
        delivery_coverage=100.0,
        seasonality_rows=100,
        gcd_run=None,
        latest_price_date=date(2026, 10, 16),
        latest_index_date=date(2026, 10, 16),
        fno_ready=False,
    )
    by_key = {item["key"]: item for item in readiness}
    assert by_key["scanner"]["status"] == "PASS"
    assert by_key["gcd"]["status"] == "REVIEW"
    assert "daily OHLCV" in by_key["gcd"]["requires"]

    plan = {item["key"]: item for item in data_health._acquisition_plan(
        security_master_symbols=2_691,
        daily_start=date(2019, 8, 23),
    )}
    assert plan["cash"]["status"] == "AUTOMATIC"
    assert plan["gcd_backfill"]["status"] == "OPTIONAL"
    assert "monthly seasonality rows must never be substituted" in plan["gcd_backfill"]["detail"]


def test_old_success_or_running_batch_cannot_certify_current_prices():
    run = SimpleNamespace(status='COMPLETED', market_date=date(2026, 10, 28), completed_at=datetime.now(timezone.utc))
    assert not data_health._verified_refresh(run, expected='2026-10-29', fresh=True)
    run.market_date = date(2026, 10, 29)
    assert data_health._verified_refresh(run, expected='2026-10-29', fresh=True)
    run.status = 'RUNNING'
    assert not data_health._verified_refresh(run, expected='2026-10-29', fresh=True)


def test_fno_ready_requires_matching_session_and_complete_verified_pairs():
    run = SimpleNamespace(status='COMPLETED', market_date=date(2026, 10, 29))
    report = {'expected_pairs': 436, 'verified_pairs': 436}
    assert data_health._fno_candles_ready(run, report, date(2026, 10, 29), '2026-10-29')
    assert not data_health._fno_candles_ready(run, report, date(2026, 10, 28), '2026-10-29')
    assert not data_health._fno_candles_ready(run, {'expected_pairs': 436, 'verified_pairs': 435}, date(2026, 10, 29), '2026-10-29')
    assert not data_health._fno_candles_ready(run, {}, date(2026, 10, 29), '2026-10-29')
