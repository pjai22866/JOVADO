"""Daily pipeline: syncs the old dashboard's SQLite data into Postgres,
then recomputes everything that depends on it. Meant to run once daily
after the legacy fetch has finished. The source formerly referenced an
external Quantora launchd job; no JOVADO scheduler has been provisioned.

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
  16. run_ema20_chartink_scan()
  17. run_tight_close_3w_scan()
  18. run_ppc_scan()
  19. run_bullish_swing_scan()
  20. run_rvb_breakout_scan()
  21. run_tight_base_3w_scan()
  22. run_setup_scan()
  23. run_shortlist_scan()
  24. run_css_scan()
  25. run_ind_strong_scan()
  26. run_sr_swave_scan()
  27. run_scan_hub_context_computation() — OBV/Deliv/Season snapshot for
      Scan Hub's "All Matches" view, computed from steps 6-26's just-
      written matched-symbol set (must run after all 21 scanners).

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
import subprocess
import sys
from pathlib import Path

from app.engines.data.jobs.compute_scan_hub_context import run_scan_hub_context_computation
from app.engines.data.jobs.recompute_verdicts import recompute_all_verdicts
from app.engines.research.all_index import run_symbol_heat_computation
from app.engines.research.big_movers import run_big_movers_scan
from app.engines.research.bullish_swing import run_bullish_swing_scan
from app.engines.research.consolidation_21d import run_consolidation_21d_scan
from app.engines.research.css import run_css_scan
from app.engines.research.cup_pattern import run_cup_pattern_scan
from app.engines.research.daily_breakout import run_daily_breakout_scan
from app.engines.research.ema20_chartink import run_ema20_chartink_scan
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

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_SYNC_SCRIPT = str(_PROJECT_ROOT / "scripts" / "sync_sqlite_daily.py")


def run_daily_pipeline() -> dict:
    logger.info("daily pipeline: starting SQLite sync")
    result = subprocess.run([sys.executable, _SYNC_SCRIPT], capture_output=True, text=True)
    sync_ok = result.returncode == 0

    if sync_ok:
        logger.info("daily pipeline: sync complete: %s", result.stdout.strip())
    else:
        logger.error(
            "daily pipeline: sync failed (continuing with existing data)\nstdout: %s\nstderr: %s",
            result.stdout, result.stderr,
        )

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
    ema20_chartink_summary = run_ema20_chartink_scan()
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

    summary = {
        "sync_ok": sync_ok,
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
        "ema20_chartink": ema20_chartink_summary,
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
    }
    logger.info("daily pipeline complete: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run_daily_pipeline())
