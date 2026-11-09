"""Daily pipeline: syncs the old dashboard's SQLite data into Postgres,
then recomputes everything that depends on it. Meant to run once daily
after the source fetch has finished. JOVADO's local 6:45 PM weekday
launchd worker invokes this module from its isolated runtime.

Chains, in order:
  1. refresh_nse_symbols() — official security master for the cash universe;
     it is one shared reference table, not a second copy in every feature.
  2. refresh_nse_eod_prices() — the preferred, validated official EOD
     source for cash OHLCV + delivery.  When it cannot prove a complete
     batch, the legacy SQLite bridge is used as a fallback instead.
  3. scripts/sync_sqlite_daily.py — run as a subprocess, not imported,
     since it's the old dashboard's SQLite data-source boundary and
     lives outside the `app` package on purpose (it's also meant to be
     runnable standalone by hand, e.g. for --catch-up).
     The official NSE F&O reference refresh then independently validates
     and fills the completed-session contract baseline; stale legacy F&O
     cannot silently count as a complete derivatives refresh.
  4. refresh_monthly_returns() — completed calendar-month seasonality only
  5. refresh_official_index_history() — completed official Nifty closes for
     all locally seeded Nifty indices, before GCD reads market/sector regime
  6. recompute_all_verdicts()
  7. run_pattern_alert_detection()
  8. run_staircase_alert_detection()
  9. run_symbol_heat_computation()
  10. run_inside_bar_scan()
  11. run_daily_breakout_scan()
  12. run_ema20_scan()
  13. run_ipo_scan()
  14. run_shoot_demand_scan()
  15. run_cup_pattern_scan()
  16. run_big_movers_scan()
  17. run_consolidation_21d_scan()
  18. run_vcp_weekly_scan()
  19. run_vcp_daily_scan()
  20. run_tight_close_3w_scan()
  21. run_ppc_scan()
  22. run_bullish_swing_scan()
  23. run_rvb_breakout_scan()
  24. run_tight_base_3w_scan()
  25. run_setup_scan()
  26. run_shortlist_scan()
  27. run_css_scan()
  28. run_ind_strong_scan()
  29. run_sr_swave_scan()
  30. run_scan_hub_context_computation() — OBV/Deliv/Season snapshot for
      Scan Hub's "All Matches" view, computed from the scanners' just-
      written matched-symbol set (must run after all 20 scanners).

This is exactly what recompute_verdicts.py / detect_pattern_alerts.py /
detect_staircase_alerts.py's own docstrings said they were waiting for
since they were built ("meant to run in-process as the last step of
the daily fetch job") — this is that trigger. Each of those can
still be run standalone for testing; this is just what calls them for
real now.

A sync failure doesn't abort the rest of the pipeline — the recompute/
detection steps still run against whatever's already in Postgres (one
day stale, not broken), same "don't let one failure block everything
else" resilience already used at the per-symbol level in each of those
three jobs, just applied at the per-step level here.
"""
from __future__ import annotations

import logging
import json
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.engines.data.jobs.compute_scan_hub_context import run_scan_hub_context_computation
from app.engines.data.jobs.compute_gcd_cycle_radar import run_gcd_cycle_radar_computation
from app.engines.data.jobs.track_gcd_cycle_outcomes import run_gcd_cycle_outcome_tracking
from app.engines.data.jobs.refresh_monthly_returns import refresh_monthly_returns
from app.engines.data.jobs.repair_index_data_gaps import recover_unseasoned_price_history
from app.engines.research.nse_index_membership import refresh_official_memberships
from app.engines.data.jobs.refresh_official_index_history import refresh_official_index_history
from app.engines.data.jobs.refresh_nse_eod_prices import recover_missing_eod_sessions, refresh_nse_eod_prices
from app.engines.data.jobs.refresh_nse_fno_reference import refresh_nse_fno_reference
from app.engines.data.jobs.refresh_nse_symbols import refresh_nse_symbols
from app.engines.data.jobs.compute_index_participation_snapshots import run_index_participation_snapshot_computation
from app.engines.data.jobs.recompute_verdicts import recompute_all_verdicts
from app.engines.data.jobs.upstox_fno_candles import run_fno_candle_refresh
from app.engines.research.all_index import run_symbol_heat_computation
from app.engines.research.big_movers import run_big_movers_scan
from app.engines.research.bullish_swing import run_bullish_swing_scan
from app.engines.research.consolidation_21d import run_consolidation_21d_scan
from app.engines.research.css import run_css_scan
from app.engines.research.cup_pattern import run_cup_pattern_scan
from app.engines.research.daily_breakout import run_daily_breakout_scan
from app.engines.research.ind_strong import run_ind_strong_scan
from app.engines.research.inside_bar import run_inside_bar_scan
from app.engines.research.ipo import run_ipo_scan
from app.engines.research.shoot_demand import run_shoot_demand_scan
from app.engines.research.twenty_ema import run_ema20_scan
from app.engines.research.pattern_alerts import run_pattern_alert_detection
from app.engines.research.ppc import run_ppc_scan
from app.engines.research.rvb_breakout import run_rvb_breakout_scan
from app.engines.research.setup import run_setup_scan
from app.engines.research.shortlist import run_shortlist_scan
from app.engines.research.sr_swave import run_sr_swave_scan
from app.engines.research.staircase_alerts import run_staircase_alert_detection
from app.engines.research.tight_base_3w import run_tight_base_3w_scan
from app.engines.research.tight_close_3w import run_tight_close_3w_scan
from app.engines.research.vcp_daily import run_vcp_daily_scan
from app.engines.research.vcp_weekly import run_vcp_weekly_scan
from app.services.scanner_formula_runner import run_user_formula_scanners
from app.services.market_reports import generate_market_report
from app.services.telegram_alerts import dispatch_gcd_cycle_alerts, dispatch_seasonality_monthly_plan
from app.core.config import settings
from app.services.market_data_freshness import latest_completed_market_date, market_source_freshness
from app.db.base import SessionLocal
from app.db.models.market_refresh_run import MarketRefreshRun
from app.db.models.prices import Price

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_SYNC_SCRIPT = str(_PROJECT_ROOT / "scripts" / "sync_sqlite_daily.py")
_PIPELINE_KEY = "daily_market_refresh"
_INDIA_TIME = ZoneInfo("Asia/Kolkata")


def _safe_json(value: object) -> dict:
    """Keep an audit record even if a job summary contains Decimal/datetime."""
    return json.loads(json.dumps(value, default=str))


def _record_refresh_start() -> str | None:
    run_id = str(uuid4())
    now = datetime.now(_INDIA_TIME)
    expected_market_date, _ = _latest_completed_market_date(now)
    try:
        with SessionLocal() as db:
            db.add(
                MarketRefreshRun(
                    run_id=run_id,
                    pipeline_key=_PIPELINE_KEY,
                    # A catch-up opened before today's close belongs to the
                    # previous completed session, not to an incomplete live
                    # session. This lets the launcher detect a genuinely
                    # missed after-market refresh without running it again.
                    market_date=expected_market_date or now.date(),
                    status="RUNNING",
                    started_at=now,
                    summary={},
                )
            )
            db.commit()
        return run_id
    except SQLAlchemyError:
        # A migration problem must not prevent the existing refresh from
        # doing its core work.  The launcher applies migrations before it
        # invokes scheduled work, so this is a safe degradation path only.
        logger.exception("daily pipeline: could not record refresh start")
        return None


def _record_refresh_finish(
    run_id: str | None,
    *,
    status: str,
    summary: dict | None = None,
    error: str | None = None,
) -> None:
    if run_id is None:
        return
    try:
        with SessionLocal() as db:
            run = db.get(MarketRefreshRun, run_id)
            if run is None:
                logger.warning("daily pipeline: refresh record %s disappeared", run_id)
                return
            run.status = status
            run.completed_at = datetime.now(_INDIA_TIME)
            run.summary = _safe_json(summary or {})
            run.error = error
            db.commit()
    except SQLAlchemyError:
        logger.exception("daily pipeline: could not record refresh completion")


def _latest_completed_market_date(now: datetime) -> tuple[date | None, str | None]:
    """Compatibility wrapper retained for the existing pipeline audit."""
    return latest_completed_market_date(now)


def _market_source_freshness() -> dict:
    return market_source_freshness()


def run_daily_pipeline() -> dict:
    run_id = _record_refresh_start()
    try:
        expected_market_date, _ = _latest_completed_market_date(datetime.now(_INDIA_TIME))
        nse_symbols_summary = refresh_nse_symbols()
        nse_eod_summary = refresh_nse_eod_prices(expected_market_date)
        nse_primary_ok = nse_eod_summary.get("status") == "COMPLETED"
        logger.info("daily pipeline: NSE EOD source outcome: %s", nse_eod_summary)

        logger.info("daily pipeline: starting legacy sync")
        # Once an official batch wins, the legacy bridge still brings in its
        # separate F&O/FII history but cannot overwrite cash prices or the
        # derived monthly seasonality master.  If NSE validation failed, it
        # remains the cash fallback exactly as before.
        sync_command = [sys.executable, _SYNC_SCRIPT, "--verify", "--skip-monthly-returns"]
        if nse_primary_ok:
            sync_command.append("--skip-prices")
        result = subprocess.run(sync_command, capture_output=True, text=True)
        legacy_sync_ok = result.returncode == 0
        # A healthy official cash batch must not be marked stale merely
        # because the optional legacy bridge is temporarily unavailable.
        sync_ok = nse_primary_ok or legacy_sync_ok

        if legacy_sync_ok:
            logger.info("daily pipeline: legacy sync complete: %s", result.stdout.strip())
        else:
            logger.error(
                "daily pipeline: legacy sync failed (cash source=%s)\nstdout: %s\nstderr: %s",
                "NSE" if nse_primary_ok else "unavailable", result.stdout, result.stderr,
            )
        # Cash and derivatives can have different publication/download
        # outcomes. Run the official F&O import after the legacy bridge so
        # its validated same-contract reference wins, even if legacy sync
        # failed. Missing F&O must be visible without blocking cash scans.
        try:
            fno_reference_summary = refresh_nse_fno_reference(expected_market_date)
        except Exception as fno_reference_error:
            logger.warning("daily pipeline: official F&O reference refresh failed (%s)", type(fno_reference_error).__name__)
            fno_reference_summary = {
                "status": "UNAVAILABLE",
                "market_date": expected_market_date.isoformat() if expected_market_date else None,
                "reason": f"Official F&O reference refresh failed ({type(fno_reference_error).__name__}).",
            }
        try:
            cash_catchup = recover_missing_eod_sessions(expected_market_date)
        except Exception as catchup_error:
            logger.warning("daily pipeline: NSE cash catch-up failed (%s)", type(catchup_error).__name__)
            cash_catchup = {"status": "RETRY_PENDING"}
        nse_eod_summary["historical_catchup"] = cash_catchup
        expected_reference_date = expected_market_date.isoformat() if expected_market_date else None
        fno_reference_ready = bool(expected_reference_date
            and fno_reference_summary.get("status") == "COMPLETED"
            and fno_reference_summary.get("market_date") == expected_reference_date)
        data_gaps = [] if fno_reference_ready else [
            f"F&O price/OI reference for {expected_reference_date or 'the latest verified completed NSE session'} is unavailable; daily derivatives classifications remain unverified."
        ]
        if data_gaps:
            logger.warning("daily pipeline: %s", data_gaps[0])
        source_freshness = _market_source_freshness()
        # Do not spend many minutes recomputing scanners, GCD and alerts from
        # yesterday's cash candle when NSE has not published today's official
        # EOD file yet.  The after-market worker retries automatically, and
        # the existing confirmed batch remains visible as historical data.
        if not (sync_ok and source_freshness.get("fresh")):
            stale_reason = source_freshness.get("reason") or "The verified daily cash source is not ready."
            summary = {
                "sync_ok": sync_ok,
                "cash_data_source": "NSE official EOD" if nse_primary_ok else "Legacy dashboard fallback",
                "nse_symbols": nse_symbols_summary,
                "nse_eod": nse_eod_summary,
                "legacy_sync_ok": legacy_sync_ok,
                "fno_reference": fno_reference_summary,
                "data_gaps": data_gaps,
                "source_freshness": source_freshness,
                "sync_output": result.stdout.strip() if sync_ok else result.stderr.strip(),
                "monthly_returns": {"status": "SKIPPED", "reason": stale_reason},
                "official_index_history": {"status": "SKIPPED", "reason": stale_reason},
                "index_participation": {"status": "SKIPPED", "reason": stale_reason},
                "fno_candles": {"status": "SKIPPED", "reason": "Cash-data refresh is pending; the independent F&O schedule remains separate."},
                "gcd_cycle_radar": {"status": "SKIPPED", "reason": stale_reason},
                "gcd_outcome_tracking": {"status": "SKIPPED", "reason": stale_reason},
                "gcd_telegram_alerts": {"status": "SKIPPED", "reason": stale_reason},
                "seasonality_telegram_alerts": {"status": "SKIPPED", "reason": stale_reason},
                "market_pulse_telegram_alerts": {"status": "SKIPPED", "reason": stale_reason},
                "daily_market_report": {"status": "SKIPPED", "issue": stale_reason},
                "user_formula_scanners": {"status": "SKIPPED", "reason": stale_reason},
            }
            _record_refresh_finish(run_id, status="COMPLETED_WITH_STALE_SOURCE", summary=summary)
            logger.info("daily pipeline retained the last confirmed batch: %s", stale_reason)
            return summary
        # Seasonality is historical evidence.  Only after a verified fresh
        # daily source do we write a newly completed calendar month; the
        # refresh job itself excludes the forming month by construction.
        latest_price_date = source_freshness.get("latest_price_date")
        if sync_ok and source_freshness.get("fresh") and latest_price_date:
            try:
                try:
                    daily_history_recovery = recover_unseasoned_price_history(date.fromisoformat(latest_price_date))
                except Exception as recovery_error:
                    logger.exception("daily pipeline: missing history recovery failed; retaining current data")
                    daily_history_recovery = {"status": "FAILED", "reason": str(recovery_error)}
                monthly_returns_summary = refresh_monthly_returns(
                    source_through=date.fromisoformat(latest_price_date)
                )
                monthly_returns_summary["daily_history_recovery"] = daily_history_recovery
            except Exception as monthly_returns_error:
                logger.exception("daily pipeline: monthly return refresh failed")
                monthly_returns_summary = {
                    "status": "FAILED",
                    "reason": f"{type(monthly_returns_error).__name__}: {monthly_returns_error}",
                }
        else:
            monthly_returns_summary = {
                "status": "SKIPPED",
                "reason": "Monthly history refresh requires a verified fresh daily price source.",
            }
        # GCD's Market & Sector regime uses completed official Nifty closes,
        # never an intraday quote. Refresh all supported indices before the
        # Radar so a newly seeded history is available to every symbol in the
        # same after-market batch.
        if sync_ok and source_freshness.get("fresh"):
            try:
                official_index_history_summary = refresh_official_index_history(
                    source_through=date.fromisoformat(latest_price_date) if latest_price_date else None
                )
            except Exception as index_history_error:
                logger.exception("daily pipeline: official index history refresh failed")
                official_index_history_summary = {
                    "status": "FAILED",
                    "reason": f"{type(index_history_error).__name__}: {index_history_error}",
                }
        else:
            official_index_history_summary = {
                "status": "SKIPPED",
                "reason": "Official index history refresh requires a verified fresh daily price source.",
            }
        # Derived breadth is stored once per index/date from the same stock
        # price, delivery and seasonality master sources. It lets Index,
        # Research and GCD reuse factual coverage-aware evidence instead of
        # each page rebuilding a slightly different aggregate.
        if sync_ok and source_freshness.get("fresh") and latest_price_date:
            try:
                try:
                    official_index_history_summary["membership_sync"] = refresh_official_memberships()
                except Exception as membership_error:
                    logger.exception("daily pipeline: membership sync failed; retaining stored lists")
                    official_index_history_summary["membership_sync"] = {"status": "FAILED", "reason": str(membership_error)}
                index_participation_summary = run_index_participation_snapshot_computation(
                    source_through=date.fromisoformat(latest_price_date)
                )
            except Exception as index_participation_error:
                logger.exception("daily pipeline: index participation snapshot failed")
                index_participation_summary = {
                    "status": "FAILED",
                    "reason": f"{type(index_participation_error).__name__}: {index_participation_error}",
                }
        else:
            index_participation_summary = {
                "status": "SKIPPED",
                "reason": "Index participation requires a verified fresh daily price source.",
            }
        # A 4:10 PM dedicated worker normally completes first. If it was
        # skipped or only partial, this call retries it; a confirmed run is a
        # cheap ALREADY_FRESH check, so the daily path never duplicates bars.
        # Its provider/token failure must never block cash, delivery, scans,
        # or the daily report; the run summary exposes it as unavailable.
        try:
            fno_candles_summary = run_fno_candle_refresh()
        except Exception as fno_error:
            logger.exception("daily pipeline: independent F&O candle refresh failed")
            fno_candles_summary = {
                "status": "FAILED",
                "reason": f"{type(fno_error).__name__}: {fno_error}",
            }

        verdicts_summary = recompute_all_verdicts()
        pattern_alerts_summary = run_pattern_alert_detection()
        staircase_alerts_summary = run_staircase_alert_detection()
        symbol_heat_summary = run_symbol_heat_computation()
        inside_bar_summary = run_inside_bar_scan()
        daily_breakout_summary = run_daily_breakout_scan()
        ema20_summary = run_ema20_scan()
        ipo_summary = run_ipo_scan()
        shoot_demand_summary = run_shoot_demand_scan()
        cup_pattern_summary = run_cup_pattern_scan()
        big_movers_summary = run_big_movers_scan()
        consolidation_21d_summary = run_consolidation_21d_scan()
        vcp_weekly_summary = run_vcp_weekly_scan()
        vcp_daily_summary = run_vcp_daily_scan()
        from app.services.native_scanner_runner import persist_native_results
        persist_native_results(date.fromisoformat(latest_price_date), {
            'native_08_daily_breakout': {'status':'COMPLETE'},
            'native_03_vcp_daily': {'status':'COMPLETE'},
        })
        tight_close_3w_summary = run_tight_close_3w_scan()
        ppc_summary = run_ppc_scan()
        bullish_swing_summary = run_bullish_swing_scan()
        rvb_breakout_summary = run_rvb_breakout_scan()
        tight_base_3w_summary = run_tight_base_3w_scan()
        setup_summary = run_setup_scan()
        shortlist_summary = run_shortlist_scan()
        css_summary = run_css_scan()
        ind_strong_summary = run_ind_strong_scan()
        sr_swave_summary = run_sr_swave_scan()
        scan_hub_context_summary = run_scan_hub_context_computation()
        try:
            gcd_cycle_radar_summary = run_gcd_cycle_radar_computation()
        except Exception as gcd_radar_error:
            logger.exception("daily pipeline: GCD Cycle Radar computation failed")
            gcd_cycle_radar_summary = {"status": "FAILED", "reason": f"{type(gcd_radar_error).__name__}: {gcd_radar_error}"}
        if sync_ok and source_freshness["fresh"] and gcd_cycle_radar_summary.get("status") == "READY":
            try:
                gcd_outcome_tracking_summary = run_gcd_cycle_outcome_tracking(
                    as_of=date.fromisoformat(gcd_cycle_radar_summary["as_of_date"])
                )
            except Exception as gcd_outcome_error:
                logger.exception("daily pipeline: GCD outcome tracking failed")
                gcd_outcome_tracking_summary = {"status": "FAILED", "reason": f"{type(gcd_outcome_error).__name__}: {gcd_outcome_error}"}
        else:
            gcd_outcome_tracking_summary = {
                "status": "SKIPPED",
                "reason": "Outcome tracking requires a fresh source and a completed GCD Radar batch.",
            }
        formula_scanner_summary = run_user_formula_scanners()
        # The Market Pulse reads the same completed market report that the
        # Indices page exposes.  Generate it before Telegram delivery so the
        # message cannot accidentally use yesterday's sector hierarchy.
        if sync_ok and source_freshness["fresh"]:
            try:
                daily_market_report_summary = generate_market_report(
                    "DAILY",
                    source_refresh_run_id=run_id,
                    market_date=date.fromisoformat(latest_price_date) if latest_price_date else None,
                )
            except Exception as report_error:
                logger.exception("daily pipeline: daily market report generation failed")
                daily_market_report_summary = {
                    "status": "UNAVAILABLE",
                    "issue": str(report_error),
                }
        else:
            daily_market_report_summary = {
                "status": "SKIPPED",
                "issue": source_freshness["reason"] or "The source refresh did not complete, so no new daily report was generated.",
            }
        # GCD messages are evaluated only from the completed, persisted
        # after-market Radar batch.  A screen refresh or manual scanner click
        # cannot create an alert, and a stale source cannot produce one.
        if sync_ok and source_freshness["fresh"] and gcd_cycle_radar_summary.get("status") == "READY":
            try:
                token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
                with SessionLocal() as db:
                    gcd_telegram_summary = dispatch_gcd_cycle_alerts(
                        db, token, date.fromisoformat(gcd_cycle_radar_summary["as_of_date"])
                    )
            except Exception as telegram_error:
                logger.exception("daily pipeline: research Telegram dispatch failed")
                gcd_telegram_summary = {"status": "FAILED", "reason": f"{type(telegram_error).__name__}: {telegram_error}"}
        else:
            gcd_telegram_summary = {
                "status": "SKIPPED",
                "reason": "GCD alerts require a fresh source and a completed GCD Radar batch.",
            }
        # Monthly historical planning is independent of GCD availability.
        # Its cards explicitly date whichever GCD context is available.
        try:
            token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
            with SessionLocal() as db:
                seasonality_telegram_summary = dispatch_seasonality_monthly_plan(db, token, date.fromisoformat(latest_price_date))
        except Exception as seasonal_error:
            logger.exception("daily pipeline: monthly Telegram planner failed")
            seasonality_telegram_summary = {"status": "FAILED", "reason": str(seasonal_error)}
        # Market Pulse+ is intentionally delivered the following market-day
        # morning, not during the evening refresh. That gives the user one
        # clear daily planning message and lets a stale source produce an
        # honest status notice instead of an old sector list.
        market_pulse_telegram_summary = {
            "status": "QUEUED_FOR_MORNING",
            "reason": "The verified Market Pulse+ will be delivered by the 08:45 IST market-day schedule.",
        }
        try:
            from app.services.telegram_research_workflow import watchlist_changes
            token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
            with SessionLocal() as db:
                watchlist_telegram_summary = watchlist_changes(db, token, date.fromisoformat(latest_price_date))
        except Exception as watchlist_error:
            logger.exception("daily pipeline: watchlist change alerts failed")
            watchlist_telegram_summary = {"status": "FAILED", "reason": str(watchlist_error)}

        summary = {
            "sync_ok": sync_ok,
            "cash_data_source": "NSE official EOD" if nse_primary_ok else "Legacy dashboard fallback",
            "nse_symbols": nse_symbols_summary,
            "nse_eod": nse_eod_summary,
            "legacy_sync_ok": legacy_sync_ok,
            "fno_reference": fno_reference_summary,
            "data_gaps": data_gaps,
            "source_freshness": source_freshness,
            "monthly_returns": monthly_returns_summary,
            "official_index_history": official_index_history_summary,
            "index_participation": index_participation_summary,
            "fno_candles": fno_candles_summary,
            "sync_output": result.stdout.strip() if sync_ok else result.stderr.strip(),
            "verdicts": verdicts_summary,
            "pattern_alerts": pattern_alerts_summary,
            "staircase_alerts": staircase_alerts_summary,
            "symbol_heat": symbol_heat_summary,
            "inside_bar": inside_bar_summary,
            "daily_breakout": daily_breakout_summary,
            "ema20": ema20_summary,
            "ipo": ipo_summary,
            "shoot_demand": shoot_demand_summary,
            "cup_pattern": cup_pattern_summary,
            "big_movers": big_movers_summary,
            "consolidation_21d": consolidation_21d_summary,
            "vcp_weekly": vcp_weekly_summary,
            "vcp_daily": vcp_daily_summary,
            "tight_close_3w": tight_close_3w_summary,
            "ppc": ppc_summary,
            "bullish_swing": bullish_swing_summary,
            "rvb_breakout": rvb_breakout_summary,
            "tight_base_3w": tight_base_3w_summary,
            "setup": setup_summary,
            "shortlist": shortlist_summary,
            "css": css_summary,
            "ind_strong": ind_strong_summary,
            "sr_swave": sr_swave_summary,
            "scan_hub_context": scan_hub_context_summary,
            "gcd_cycle_radar": gcd_cycle_radar_summary,
            "seasonality_telegram_alerts": seasonality_telegram_summary,
            "market_pulse_telegram_alerts": market_pulse_telegram_summary,
            "watchlist_telegram_alerts": watchlist_telegram_summary,
            "gcd_outcome_tracking": gcd_outcome_tracking_summary,
            "gcd_telegram_alerts": gcd_telegram_summary,
            "user_formula_scanners": formula_scanner_summary,
        }
        summary["daily_market_report"] = daily_market_report_summary
        final_status = "COMPLETED" if sync_ok and source_freshness["fresh"] else "COMPLETED_WITH_STALE_SOURCE"
        _record_refresh_finish(run_id, status=final_status, summary=summary)
        if final_status == 'COMPLETED':
            try:
                from app.services.telegram_daily_review import daily_review
                with SessionLocal() as db:
                    daily_review(db, settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None, date.fromisoformat(latest_price_date))
                    from app.services.telegram_official_events import official_watchlist_events
                    official_watchlist_events(db, settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None)
            except Exception as review_error:
                logger.warning('Daily Telegram review deferred (%s)', type(review_error).__name__)
        logger.info("daily pipeline complete: %s", summary)
        return summary
    except Exception as exc:
        _record_refresh_finish(run_id, status="FAILED", error=str(exc))
        logger.exception("daily pipeline failed")
        raise


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_daily_pipeline())
