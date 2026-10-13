"""Daily pipeline: syncs the old dashboard's SQLite data into Postgres,
then recomputes everything that depends on it. Meant to run once daily
after the source fetch has finished. JOVADO's local 6:45 PM weekday
launchd worker invokes this module from its isolated runtime.

Chains, in order:
  1. scripts/sync_sqlite_daily.py — run as a subprocess, not imported,
     since it's the old dashboard's SQLite data-source boundary and
     lives outside the `app` package on purpose (it's also meant to be
     runnable standalone by hand, e.g. for --catch-up).
  2. recompute_all_verdicts()
  3. run_pattern_alert_detection()
  4. run_staircase_alert_detection()
  5. run_symbol_heat_computation()
  6. run_inside_bar_scan()
  7. run_daily_breakout_scan()
  8. run_ema20_scan()
  9. run_ipo_scan()
  10. run_shoot_demand_scan()
  11. run_cup_pattern_scan()
  12. run_big_movers_scan()
  13. run_consolidation_21d_scan()
  14. run_vcp_weekly_scan()
  15. run_vcp_daily_scan()
  16. run_tight_close_3w_scan()
  17. run_ppc_scan()
  18. run_bullish_swing_scan()
  19. run_rvb_breakout_scan()
  20. run_tight_base_3w_scan()
  21. run_setup_scan()
  22. run_shortlist_scan()
  23. run_css_scan()
  24. run_ind_strong_scan()
  25. run_sr_swave_scan()
  26. run_scan_hub_context_computation() — OBV/Deliv/Season snapshot for
      Scan Hub's "All Matches" view, computed from steps 6-25's just-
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
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.engines.data.jobs.compute_scan_hub_context import run_scan_hub_context_computation
from app.engines.data.jobs.compute_gcd_cycle_radar import run_gcd_cycle_radar_computation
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
from app.services.telegram_alerts import dispatch_gcd_cycle_alerts
from app.core.config import settings
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.db.base import SessionLocal
from app.db.models.market_refresh_run import MarketRefreshRun
from app.db.models.prices import Price

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_SYNC_SCRIPT = str(_PROJECT_ROOT / "scripts" / "sync_sqlite_daily.py")
_PIPELINE_KEY = "daily_market_refresh"
_INDIA_TIME = ZoneInfo("Asia/Kolkata")
_AFTER_MARKET_REFRESH_TIME = (16, 0)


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
    """Return the newest NSE session whose daily candle should be complete.

    Before the after-market window, the newest valid target is the prior NSE
    session. After that window it is today's session. This keeps a morning
    app launch from incorrectly expecting a candle that is still forming.
    """
    refresh_hour, refresh_minute = _AFTER_MARKET_REFRESH_TIME
    candidate = now.date()
    if (now.hour, now.minute) < (refresh_hour, refresh_minute):
        candidate -= timedelta(days=1)

    for _ in range(14):
        try:
            calendar = build_nse_capital_market_calendar(candidate.year)
            if calendar.session_for(candidate) is not None:
                return candidate, None
        except ValueError:
            # Calendars beyond the verified manifest use a conservative
            # weekday fallback. A future holiday will not be claimed as a
            # confirmed session until its official calendar is added.
            if candidate.weekday() < 5:
                return candidate, "Verified NSE calendar unavailable; using weekday fallback."
        candidate -= timedelta(days=1)
    return None, "No completed NSE capital-market session could be resolved."


def _market_source_freshness() -> dict:
    """Prove that the latest completed source candle exists before reporting.

    A successful incremental sync can legitimately move zero rows when the
    legacy writer has not finished yet.  Treating that as fresh would create a
    plausible but incorrect after-market report, so freshness is checked
    against the current NSE session and the actual newest local price date.
    """
    now = datetime.now(_INDIA_TIME)
    expected_date, calendar_note = _latest_completed_market_date(now)
    if expected_date is None:
        return {
            "expected_market_date": None,
            "latest_price_date": None,
            "fresh": False,
            "reason": calendar_note,
        }

    try:
        with SessionLocal() as db:
            latest_price_date = db.scalar(select(func.max(Price.date)))
    except SQLAlchemyError as exc:
        return {
            "expected_market_date": expected_date.isoformat(),
            "latest_price_date": None,
            "fresh": False,
            "reason": f"Could not verify the latest local price date: {exc}",
        }

    fresh = latest_price_date == expected_date
    return {
        "expected_market_date": expected_date.isoformat(),
        "latest_price_date": latest_price_date.isoformat() if latest_price_date else None,
        "fresh": fresh,
        "reason": (
            calendar_note
            if fresh and calendar_note
            else None
            if fresh
            else "Latest local price date does not match the latest completed NSE session."
        ),
    }


def run_daily_pipeline() -> dict:
    run_id = _record_refresh_start()
    try:
        logger.info("daily pipeline: starting SQLite sync")
        # Verification is part of every automatic run. A source table that
        # remains ahead makes sync_ok false, so reports never quietly call
        # mismatched data fresh.
        result = subprocess.run([sys.executable, _SYNC_SCRIPT, "--verify"], capture_output=True, text=True)
        sync_ok = result.returncode == 0

        if sync_ok:
            logger.info("daily pipeline: sync complete: %s", result.stdout.strip())
        else:
            logger.error(
                "daily pipeline: sync failed (continuing with existing data)\nstdout: %s\nstderr: %s",
                result.stdout, result.stderr,
            )
        source_freshness = _market_source_freshness()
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
        formula_scanner_summary = run_user_formula_scanners()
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
                logger.exception("daily pipeline: GCD Telegram dispatch failed")
                gcd_telegram_summary = {"status": "FAILED", "reason": f"{type(telegram_error).__name__}: {telegram_error}"}
        else:
            gcd_telegram_summary = {
                "status": "SKIPPED",
                "reason": "GCD alerts require a fresh source and a completed GCD Radar batch.",
            }

        summary = {
            "sync_ok": sync_ok,
            "source_freshness": source_freshness,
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
            "gcd_telegram_alerts": gcd_telegram_summary,
            "user_formula_scanners": formula_scanner_summary,
        }
        if sync_ok and source_freshness["fresh"]:
            try:
                summary["daily_market_report"] = generate_market_report(
                    "DAILY", source_refresh_run_id=run_id
                )
            except Exception as report_error:
                # The refresh itself remains valid even if one report source
                # is temporarily unavailable.  The report screen will show a
                # clear missing/partial state instead of stale invented data.
                logger.exception("daily pipeline: daily market report generation failed")
                summary["daily_market_report"] = {
                    "status": "UNAVAILABLE",
                    "issue": str(report_error),
                }
        else:
            summary["daily_market_report"] = {
                "status": "SKIPPED",
                "issue": source_freshness["reason"] or "The source refresh did not complete, so no new daily report was generated.",
            }
        final_status = "COMPLETED" if sync_ok and source_freshness["fresh"] else "COMPLETED_WITH_STALE_SOURCE"
        _record_refresh_finish(run_id, status=final_status, summary=summary)
        logger.info("daily pipeline complete: %s", summary)
        return summary
    except Exception as exc:
        _record_refresh_finish(run_id, status="FAILED", error=str(exc))
        logger.exception("daily pipeline failed")
        raise


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_daily_pipeline())
