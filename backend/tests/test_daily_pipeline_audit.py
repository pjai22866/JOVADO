from contextlib import nullcontext
from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from unittest.mock import Mock

import pytest

from app.engines.data.jobs import daily_pipeline


_PIPELINE_STEPS = (
    "recover_unseasoned_price_history",
    "refresh_official_memberships",
    "refresh_monthly_returns",
    "refresh_official_index_history",
    "run_index_participation_snapshot_computation",
    "recompute_all_verdicts",
    "run_pattern_alert_detection",
    "run_staircase_alert_detection",
    "run_symbol_heat_computation",
    "run_inside_bar_scan",
    "run_daily_breakout_scan",
    "run_ema20_scan",
    "run_ipo_scan",
    "run_shoot_demand_scan",
    "run_cup_pattern_scan",
    "run_big_movers_scan",
    "run_consolidation_21d_scan",
    "run_vcp_weekly_scan",
    "run_vcp_daily_scan",
    "run_tight_close_3w_scan",
    "run_ppc_scan",
    "run_bullish_swing_scan",
    "run_rvb_breakout_scan",
    "run_tight_base_3w_scan",
    "run_setup_scan",
    "run_shortlist_scan",
    "run_css_scan",
    "run_ind_strong_scan",
    "run_sr_swave_scan",
    "run_scan_hub_context_computation",
    "run_gcd_cycle_radar_computation",
    "run_user_formula_scanners",
)


def _make_pipeline_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    # Pipeline tests must neither acquire provider data nor dispatch or
    # persist research outside their isolated mocks.
    monkeypatch.setattr(daily_pipeline, "SessionLocal", lambda: nullcontext(object()))
    monkeypatch.setattr("app.services.native_scanner_runner.persist_native_results", lambda *_args, **_kwargs: None)
    monkeypatch.setattr("app.services.telegram_research_workflow.watchlist_changes", lambda *_args, **_kwargs: {"status": "READY"})
    monkeypatch.setattr("app.services.telegram_daily_review.daily_review", lambda *_args, **_kwargs: None)
    monkeypatch.setattr("app.services.telegram_official_events.official_watchlist_events", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(daily_pipeline, "_latest_completed_market_date", lambda *_args: (date(2026, 9, 30), None))
    monkeypatch.setattr(daily_pipeline, "refresh_nse_fno_reference", lambda target=None: {"status": "COMPLETED", "market_date": target.isoformat()})
    monkeypatch.setattr(
        daily_pipeline.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="synced", stderr=""),
    )
    for name in _PIPELINE_STEPS:
        monkeypatch.setattr(daily_pipeline, name, lambda *_args, **_kwargs: {"ok": True})
    monkeypatch.setattr(daily_pipeline, "generate_market_report", lambda *_args, **_kwargs: {"status": "COMPLETED"})
    monkeypatch.setattr(daily_pipeline, "dispatch_gcd_cycle_alerts", lambda *_args, **_kwargs: {"status": "READY"})
    monkeypatch.setattr(daily_pipeline, "dispatch_seasonality_monthly_plan", lambda *_args, **_kwargs: {"status": "READY"})
    monkeypatch.setattr(
        daily_pipeline,
        "_market_source_freshness",
        lambda: {"fresh": True, "reason": None, "latest_price_date": "2026-09-30"},
    )
    monkeypatch.setattr(daily_pipeline, "run_fno_candle_refresh", lambda: {"status": "ALREADY_FRESH"})
    monkeypatch.setattr(daily_pipeline, "recover_missing_eod_sessions", lambda _day: {"pending": []})
    monkeypatch.setattr(
        daily_pipeline,
        "refresh_nse_eod_prices",
        lambda *_args, **_kwargs: {"status": "FALLBACK_REQUIRED", "reason": "test legacy path"},
    )
    monkeypatch.setattr(
        daily_pipeline,
        "refresh_nse_symbols",
        lambda *_args, **_kwargs: {"status": "COMPLETED", "accepted_rows": 2691},
    )


def test_daily_pipeline_records_a_completed_fresh_run(monkeypatch: pytest.MonkeyPatch):
    _make_pipeline_fast(monkeypatch)
    finished = Mock()
    monkeypatch.setattr(daily_pipeline, "_record_refresh_start", lambda: "run-1")
    monkeypatch.setattr(daily_pipeline, "_record_refresh_finish", finished)

    summary = daily_pipeline.run_daily_pipeline()

    assert summary["sync_ok"] is True
    assert finished.call_args.kwargs["status"] == "COMPLETED"
    assert finished.call_args.kwargs["summary"]["user_formula_scanners"] == {"ok": True}
    assert finished.call_args.kwargs["summary"]["monthly_returns"] == {"ok": True, "daily_history_recovery": {"ok": True}}
    assert finished.call_args.kwargs["summary"]["nse_symbols"]["accepted_rows"] == 2691
    assert finished.call_args.kwargs["summary"]["daily_market_report"]["status"] == "COMPLETED"
    assert finished.call_args.kwargs["summary"]["market_pulse_telegram_alerts"]["status"] == "QUEUED_FOR_MORNING"


def test_daily_pipeline_marks_stale_source_without_discarding_existing_data(monkeypatch: pytest.MonkeyPatch):
    _make_pipeline_fast(monkeypatch)
    monkeypatch.setattr(
        daily_pipeline.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stdout="", stderr="source unavailable"),
    )
    finished = Mock()
    monkeypatch.setattr(daily_pipeline, "_record_refresh_start", lambda: "run-2")
    monkeypatch.setattr(daily_pipeline, "_record_refresh_finish", finished)

    summary = daily_pipeline.run_daily_pipeline()

    assert summary["sync_ok"] is False
    assert finished.call_args.kwargs["status"] == "COMPLETED_WITH_STALE_SOURCE"


def test_daily_pipeline_skips_expensive_scans_when_cash_source_is_not_fresh(monkeypatch: pytest.MonkeyPatch):
    _make_pipeline_fast(monkeypatch)
    monkeypatch.setattr(
        daily_pipeline,
        "_market_source_freshness",
        lambda: {"fresh": False, "reason": "Official EOD file is pending.", "latest_price_date": "2026-10-16"},
    )
    monkeypatch.setattr(daily_pipeline, "run_gcd_cycle_radar_computation", lambda: (_ for _ in ()).throw(AssertionError("GCD must not run on stale cash data")))
    finished = Mock()
    monkeypatch.setattr(daily_pipeline, "_record_refresh_start", lambda: "run-stale")
    monkeypatch.setattr(daily_pipeline, "_record_refresh_finish", finished)

    summary = daily_pipeline.run_daily_pipeline()

    assert summary["gcd_cycle_radar"]["status"] == "SKIPPED"
    assert summary["gcd_telegram_alerts"]["status"] == "SKIPPED"
    assert summary["market_pulse_telegram_alerts"]["status"] == "SKIPPED"
    assert finished.call_args.kwargs["status"] == "COMPLETED_WITH_STALE_SOURCE"


def test_daily_pipeline_keeps_legacy_prices_out_after_validated_nse_batch(monkeypatch: pytest.MonkeyPatch):
    _make_pipeline_fast(monkeypatch)
    command = Mock(return_value=SimpleNamespace(returncode=0, stdout="legacy supplemental synced", stderr=""))
    monkeypatch.setattr(daily_pipeline.subprocess, "run", command)
    monkeypatch.setattr(
        daily_pipeline,
        "refresh_nse_eod_prices",
        lambda *_args, **_kwargs: {"status": "COMPLETED", "market_date": "2026-09-30", "accepted_rows": 1800},
    )
    monkeypatch.setattr(daily_pipeline, "_record_refresh_start", lambda: "run-nse")
    monkeypatch.setattr(daily_pipeline, "_record_refresh_finish", Mock())

    summary = daily_pipeline.run_daily_pipeline()

    assert "--skip-prices" in command.call_args.args[0]
    assert "--skip-monthly-returns" in command.call_args.args[0]
    assert summary["sync_ok"] is True
    assert summary["cash_data_source"] == "NSE official EOD"


def test_daily_pipeline_records_a_failure_before_reraising(monkeypatch: pytest.MonkeyPatch):
    _make_pipeline_fast(monkeypatch)
    finished = Mock()
    monkeypatch.setattr(daily_pipeline, "_record_refresh_start", lambda: "run-3")
    monkeypatch.setattr(daily_pipeline, "_record_refresh_finish", finished)
    monkeypatch.setattr(daily_pipeline, "recompute_all_verdicts", lambda: (_ for _ in ()).throw(RuntimeError("bad step")))

    with pytest.raises(RuntimeError, match="bad step"):
        daily_pipeline.run_daily_pipeline()

    assert finished.call_args.kwargs == {"status": "FAILED", "error": "bad step"}


def test_official_fno_reference_runs_after_failed_legacy_sync_when_cash_is_fresh(monkeypatch: pytest.MonkeyPatch):
    _make_pipeline_fast(monkeypatch)
    order = []
    def legacy(*_args, **_kwargs):
        order.append("legacy")
        return SimpleNamespace(returncode=1, stdout="", stderr="legacy unavailable")
    def official_fno(target):
        order.append("official_fno")
        assert target == date(2026, 9, 30)
        return {"status": "COMPLETED", "market_date": "2026-09-30", "accepted_rows": 650}
    monkeypatch.setattr(daily_pipeline.subprocess, "run", legacy)
    monkeypatch.setattr(daily_pipeline, "refresh_nse_fno_reference", official_fno)
    monkeypatch.setattr(daily_pipeline, "refresh_nse_eod_prices", lambda *_args: {"status": "COMPLETED"})
    monkeypatch.setattr(daily_pipeline, "_record_refresh_start", lambda: "run-independent-fno")
    finished = Mock()
    monkeypatch.setattr(daily_pipeline, "_record_refresh_finish", finished)

    summary = daily_pipeline.run_daily_pipeline()

    assert order == ["legacy", "official_fno"]
    assert summary["legacy_sync_ok"] is False
    assert summary["sync_ok"] is True
    assert summary["fno_reference"]["accepted_rows"] == 650
    assert summary["data_gaps"] == []
    assert finished.call_args.kwargs["status"] == "COMPLETED"


def test_missing_official_fno_reference_is_reported_without_blocking_cash(monkeypatch: pytest.MonkeyPatch):
    _make_pipeline_fast(monkeypatch)
    monkeypatch.setattr(daily_pipeline, "refresh_nse_fno_reference", lambda *_args: {
        "status": "UNAVAILABLE", "market_date": "2026-09-30", "reason": "Official file pending",
    })
    monkeypatch.setattr(daily_pipeline, "_record_refresh_start", lambda: "run-fno-gap")
    finished = Mock()
    monkeypatch.setattr(daily_pipeline, "_record_refresh_finish", finished)
    verdicts = Mock(return_value={"ok": True})
    monkeypatch.setattr(daily_pipeline, "recompute_all_verdicts", verdicts)

    summary = daily_pipeline.run_daily_pipeline()

    verdicts.assert_called_once()
    assert summary["fno_reference"]["status"] == "UNAVAILABLE"
    assert "2026-09-30" in summary["data_gaps"][0]
    assert "unverified" in summary["data_gaps"][0]
    assert finished.call_args.kwargs["status"] == "COMPLETED"


def test_official_fno_unexpected_failure_is_safe_and_stale_cash_summary_keeps_gap(monkeypatch: pytest.MonkeyPatch):
    _make_pipeline_fast(monkeypatch)
    def unavailable(*_args):
        raise RuntimeError("provider error text must not be exposed")
    monkeypatch.setattr(daily_pipeline, "refresh_nse_fno_reference", unavailable)
    monkeypatch.setattr(daily_pipeline, "_market_source_freshness", lambda: {
        "fresh": False, "reason": "Official cash file pending", "latest_price_date": "2026-09-29",
    })
    monkeypatch.setattr(daily_pipeline, "_record_refresh_start", lambda: "run-both-gaps")
    finished = Mock()
    monkeypatch.setattr(daily_pipeline, "_record_refresh_finish", finished)

    summary = daily_pipeline.run_daily_pipeline()

    assert summary["fno_reference"] == {
        "status": "UNAVAILABLE", "market_date": "2026-09-30",
        "reason": "Official F&O reference refresh failed (RuntimeError).",
    }
    assert summary["data_gaps"]
    assert summary["gcd_cycle_radar"]["status"] == "SKIPPED"
    assert finished.call_args.kwargs["status"] == "COMPLETED_WITH_STALE_SOURCE"


def test_refresh_summary_is_safe_for_jsonb_storage():
    encoded = daily_pipeline._safe_json({"value": {1, 2}, "when": object()})

    assert encoded["value"] in ("{1, 2}", "{2, 1}")
    assert isinstance(encoded["when"], str)


def test_completed_market_session_uses_prior_session_before_after_market_window():
    target, note = daily_pipeline._latest_completed_market_date(
        datetime(2026, 9, 30, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    )

    assert target is not None
    assert target.isoformat() == "2026-09-29"
    assert note is None


def test_completed_market_session_uses_today_after_after_market_window():
    target, note = daily_pipeline._latest_completed_market_date(
        datetime(2026, 9, 30, 18, 45, tzinfo=ZoneInfo("Asia/Kolkata"))
    )

    assert target is not None
    assert target.isoformat() == "2026-09-30"
    assert note is None
