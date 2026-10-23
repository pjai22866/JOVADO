"""Run JOVADO's existing Scan Hub engines from Scanner Workspace.

The Scan Hub owns 20 local engines. This adapter runs those exact engines and
copies their completed-day matches into the shared Scanner Workspace shape. It
does not scrape or approximate a Chartink URL-only scanner.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timezone
from uuid import uuid4

from sqlalchemy import delete, func, select

from app.db.base import SessionLocal
from app.db.models import (
    BigMoversAlert, BullishSwingAlert, Consolidation21dAlert, CssAlert,
    CupPatternAlert, DailyBreakoutAlert, Ema20Alert,
    IndStrongAlert, InsideBarAlert, IpoAlert, PpcAlert, RvbBreakoutAlert,
    ScannerMembership, ScannerRun, SetupAlert, ShootDemandAlert,
    ShortlistAlert, SrSwaveAlert, TightBase3wAlert, TightClose3wAlert,
    VcpDailyAlert, VcpWeeklyAlert,
)
from app.db.models.prices import Price
from app.engines.research.big_movers import run_big_movers_scan
from app.engines.research.bullish_swing import run_bullish_swing_scan
from app.engines.research.consolidation_21d import run_consolidation_21d_scan
from app.engines.research.css import run_css_scan
from app.engines.research.cup_pattern import run_cup_pattern_scan
from app.engines.research.daily_breakout import run_daily_breakout_scan
from app.engines.research.ind_strong import run_ind_strong_scan
from app.engines.research.inside_bar import run_inside_bar_scan
from app.engines.research.ipo import run_ipo_scan
from app.engines.research.ppc import run_ppc_scan
from app.engines.research.rvb_breakout import run_rvb_breakout_scan
from app.engines.research.setup import run_setup_scan
from app.engines.research.shortlist import run_shortlist_scan
from app.engines.research.shoot_demand import run_shoot_demand_scan
from app.engines.research.sr_swave import run_sr_swave_scan
from app.engines.research.tight_base_3w import run_tight_base_3w_scan
from app.engines.research.tight_close_3w import run_tight_close_3w_scan
from app.engines.research.twenty_ema import run_ema20_scan
from app.engines.research.vcp_daily import run_vcp_daily_scan
from app.engines.research.vcp_weekly import run_vcp_weekly_scan


NativeRunner = Callable[[], dict]


NATIVE_SCANNER_SPECS: tuple[tuple[str, str, type, NativeRunner], ...] = (
    ("native_01_consolidation_21d", "21-Day Consolidation", Consolidation21dAlert, run_consolidation_21d_scan),
    ("native_02_vcp_weekly", "VCP", VcpWeeklyAlert, run_vcp_weekly_scan),
    ("native_03_vcp_daily", "VCP (Daily)", VcpDailyAlert, run_vcp_daily_scan),
    ("native_04_rvb_breakout", "RVB Breakout", RvbBreakoutAlert, run_rvb_breakout_scan),
    ("native_05_tight_base_3w", "3-Week Tight Base", TightBase3wAlert, run_tight_base_3w_scan),
    ("native_06_inside_bar", "Inside Bar", InsideBarAlert, run_inside_bar_scan),
    ("native_07_shoot_demand", "Shoot Demand", ShootDemandAlert, run_shoot_demand_scan),
    ("native_08_daily_breakout", "Daily Breakout", DailyBreakoutAlert, run_daily_breakout_scan),
    ("native_09_ema20", "20 EMA", Ema20Alert, run_ema20_scan),
    ("native_10_tight_close_3w", "3-Week Tight Close", TightClose3wAlert, run_tight_close_3w_scan),
    ("native_11_cup_pattern", "Cup Pattern", CupPatternAlert, run_cup_pattern_scan),
    ("native_12_setup", "Setup", SetupAlert, run_setup_scan),
    ("native_13_shortlist", "Shortlist", ShortlistAlert, run_shortlist_scan),
    ("native_14_css", "CSS", CssAlert, run_css_scan),
    ("native_15_industry_strong", "Industry Strong", IndStrongAlert, run_ind_strong_scan),
    ("native_16_ppc", "PPC", PpcAlert, run_ppc_scan),
    ("native_17_big_movers", "Big Movers", BigMoversAlert, run_big_movers_scan),
    ("native_18_sr_swave", "S/R Swing Wave", SrSwaveAlert, run_sr_swave_scan),
    ("native_19_bullish_swing", "Bullish Swing", BullishSwingAlert, run_bullish_swing_scan),
    ("native_20_ipo", "IPO", IpoAlert, run_ipo_scan),
)


def run_native_scanners(
    as_of_date: date | None = None,
    *,
    scanner_ids: tuple[str, ...] | None = None,
) -> dict[str, object]:
    """Run every local engine, or one named engine, and persist its output."""
    specs = NATIVE_SCANNER_SPECS
    if scanner_ids is not None:
        wanted = set(scanner_ids)
        known = {spec[0] for spec in NATIVE_SCANNER_SPECS}
        unknown = wanted - known
        if unknown:
            raise ValueError(f"Unknown native scanner id: {', '.join(sorted(unknown))}")
        specs = tuple(spec for spec in NATIVE_SCANNER_SPECS if spec[0] in wanted)
    with SessionLocal() as db:
        target_date = as_of_date or db.scalar(select(func.max(Price.date)))
    if target_date is None:
        return {"status": "NO_PRICE_DATA", "runs": []}

    execution: dict[str, dict[str, object]] = {}
    for scanner_id, _label, _model, runner in specs:
        try:
            execution[scanner_id] = {"status": "COMPLETE", "summary": runner()}
        except Exception as exc:  # Continue with independent scanners.
            execution[scanner_id] = {"status": "FAILED", "reason": f"{type(exc).__name__}: {exc}"}

    return persist_native_results(target_date, execution, specs)


def persist_native_results(target_date, execution, specs=None):
    """Index completed engine outputs without running an engine a second time."""
    specs = specs if specs is not None else tuple(s for s in NATIVE_SCANNER_SPECS if s[0] in execution)
    summaries: list[dict[str, object]] = []
    with SessionLocal() as db:
        for scanner_id, label, model, _runner in specs:
            outcome = execution[scanner_id]
            existing = db.scalar(select(ScannerRun).where(
                ScannerRun.scanner_id == scanner_id,
                ScannerRun.as_of_date == target_date,
                ScannerRun.run_kind == "native_engine",
            ))
            if existing:
                db.execute(delete(ScannerMembership).where(ScannerMembership.run_id == existing.run_id))
                run = existing
            else:
                run = ScannerRun(
                    run_id=str(uuid4()), scanner_id=scanner_id, as_of_date=target_date, run_kind="native_engine"
                )
                db.add(run)
                db.flush()

            matched_rows = db.scalars(
                select(model).where(model.as_of_date == target_date).order_by(model.symbol)
            ).all()
            matches = matched_rows if outcome["status"] == "COMPLETE" else []
            run.status = str(outcome["status"])
            run.source_count = len(matches)
            run.source_url = None
            run.metadata_json = {
                "integrity": "native_jovado_engine",
                "engine_label": label,
                "as_of": str(target_date),
                # Engine summaries can contain database-native values.  The
                # durable workspace record only needs its own audit status;
                # retaining the raw summary here could make one scanner's
                # serialization issue block all independent scanners.
                "engine_status": str(outcome["status"]),
                **({"reason": outcome.get("reason")} if "reason" in outcome else {}),
            }
            run.imported_at = datetime.now(timezone.utc)
            if outcome["status"] == "COMPLETE":
                for row in matches:
                    db.add(ScannerMembership(
                        membership_id=str(uuid4()), run_id=run.run_id, scanner_id=scanner_id,
                        as_of_date=target_date, symbol=row.symbol, result_status="MATCH",
                        evidence={"reason": f"Matched by the local {label} engine.", "engine": label},
                    ))
            summaries.append({"scanner_id": scanner_id, "label": label, "status": outcome["status"], "matches": len(matches)})
        db.commit()

    failed = sum(item["status"] == "FAILED" for item in summaries)
    return {
        "status": "COMPLETE" if failed == 0 else "PARTIAL",
        "as_of_date": str(target_date),
        "native_scanners": len(specs),
        "completed": sum(item["status"] == "COMPLETE" for item in summaries),
        "failed": failed,
        "runs": summaries,
    }
