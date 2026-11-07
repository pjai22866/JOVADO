"""Request-driven paper-plan history; no scanner, worker, alerts or orders."""
from datetime import datetime
from typing import Literal
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from app.db.models.research_replay import ResearchReplayPlan
from app.domains.research_v2.contracts import CanonicalCandle, CanonicalMarketSnapshot, ContractModel
from app.domains.research_v2.execution_replay import (
    ExecutionReplayResult, ReleasedReplayPlan, ReplayAssumptions, ReplayState, release_identity, replay_plan,
)
from app.domains.research_v2.orchestrator import CanonicalResearchReport


class SavedReplayView(ContractModel):
    release: ReleasedReplayPlan
    result: ExecutionReplayResult


class ReplayHistory(ContractModel):
    storage: Literal["AVAILABLE", "UNAVAILABLE"]
    plans: tuple[SavedReplayView, ...] = ()
    note: str = "Paper replay only. Updated when this stock report is opened/refreshed; no orders or background scanning. Zero slippage is an explicit model assumption, not a guarantee. Missing cost rate leaves net P&L unknown."


def _basis(snapshot, frame):
    source = frame.source
    return dict(instrument_id=snapshot.instrument.instrument_id,
        provider=source.provider.value if source else None,
        provider_key=source.provider_instrument_key if source else None,
        adjustment=source.adjustment_mode.value if source else None,
        session_policy=snapshot.provider_policy_version)


def load_replays(db: Session, symbol: str, limit: int = 12, offset: int = 0) -> ReplayHistory:
    rows = db.scalars(select(ResearchReplayPlan).where(ResearchReplayPlan.symbol == symbol.upper())
        .order_by(ResearchReplayPlan.released_at.desc(), ResearchReplayPlan.plan_id)
        .limit(max(1,min(limit,100))).offset(max(0,offset))).all()
    return ReplayHistory(storage="AVAILABLE", plans=tuple(SavedReplayView(
        release=ReleasedReplayPlan.model_validate(r.release), result=ExecutionReplayResult.model_validate(r.result)) for r in rows))


def observe_replays(db: Session, report: CanonicalResearchReport, snapshot: CanonicalMarketSnapshot,
                    *, observed_at: datetime) -> ReplayHistory:
    symbol = snapshot.instrument.trading_symbol
    if snapshot.instrument.segment != "NSE_EQ":
        return ReplayHistory(storage="UNAVAILABLE", note="Saved per-share paper replay currently supports NSE cash-equity instruments only.")
    if db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key":f"research-replay:{symbol}"})
    frames = {f.timeframe:f for f in snapshot.timeframes}
    # Only the selected, non-conflicting lane candidate is observed. No promotion
    # of arbitrary ready alternatives and no retroactive historical plan creation.
    for lane in report.strategy_registry.lanes:
        candidate = next((c for c in lane.candidates if c.candidate_id == lane.preferred_candidate_id), None)
        frame = frames[lane.timeframe]
        audit = next((a for a in report.level_validation.timeframes if a.timeframe == lane.timeframe), None) if report.level_validation else None
        if (candidate is None or not candidate.entry_ready or lane.conflict or not frame.confirmed_candles
                or audit is None or audit.errors):
            continue
        anchor = frame.confirmed_candles[-1]
        assumptions = ReplayAssumptions(minimum_entry_reward_to_risk=report.strategy_registry.personal_profile.minimum_reward_to_risk)
        identity = release_identity(snapshot.instrument.instrument_id, lane.timeframe, candidate.family,
            candidate.direction, anchor.end_at.isoformat(), candidate.plan.model_dump_json(),
            report.strategy_registry.engine_version, _basis(snapshot, frame), assumptions.model_dump_json())
        if db.get(ResearchReplayPlan, identity) is not None:
            continue
        release = ReleasedReplayPlan(plan_id=identity, symbol=symbol, timeframe=lane.timeframe,
            family=candidate.family.value, direction=candidate.direction,
            released_at=max(observed_at, snapshot.as_of, anchor.end_at), signal_confirmed_at=anchor.end_at,
            anchor_candle_id=anchor.candle_id, snapshot_id=snapshot.snapshot_id, plan=candidate.plan, assumptions=assumptions,
            report_id=report.report_id, candidate=candidate,
            source_engine_versions=(report.strategy_registry.engine_version, report.reports.market_structure.engine_version,
                report.reports.support_resistance.engine_version, report.reports.fair_value_gaps.engine_version,
                report.reports.order_blocks.engine_version))
        result = replay_plan(release, ())
        db.add(ResearchReplayPlan(plan_id=identity, symbol=symbol, released_at=release.released_at,
            release=release.model_dump(mode="json"), source_basis=_basis(snapshot,frame),
            candles=[anchor.model_dump(mode="json")], result=result.model_dump(mode="json")))
    db.flush()
    # Closed/ambiguous outcomes retain their evidence and prices permanently.
    rows = db.scalars(select(ResearchReplayPlan).where(
        ResearchReplayPlan.symbol == symbol,
        ResearchReplayPlan.result["state"].as_string().in_([ReplayState.WAITING.value, ReplayState.OPEN.value]),
    )).all()
    for row in rows:
        old_result = ExecutionReplayResult.model_validate(row.result)
        if old_result.state not in {ReplayState.WAITING, ReplayState.OPEN}:
            continue
        release = ReleasedReplayPlan.model_validate(row.release)
        if snapshot.as_of < release.released_at:
            continue
        frame = frames[release.timeframe]
        if not frame.confirmed_candles:
            continue
        stored = [CanonicalCandle.model_validate(c) for c in row.candles]
        error = None
        if row.source_basis != _basis(snapshot,frame):
            error = "Provider, instrument, adjustment or session basis changed. Frozen plan not recomputed."
        elif frame.confirmed_candles[0].start_at > stored[-1].end_at:
            error = "History no longer overlaps saved observations; missing bars cannot be silently skipped."
        merged = {c.candle_id:c for c in stored}
        first = stored[0].start_at
        for c in frame.confirmed_candles:
            if c.start_at < first or c.end_at > snapshot.as_of:
                continue
            previous = merged.get(c.candle_id)
            # Retrieval times may change. Prices, volume and candle boundaries may not.
            signature = lambda b: (b.start_at,b.end_at,b.open,b.high,b.low,b.close,b.volume)
            if previous is not None and signature(previous) != signature(c):
                error = "Previously saved candle was revised. Replay withheld; original plan/evidence preserved."
                break
            if previous is None:
                merged[c.candle_id] = c
        if error:
            row.result = ExecutionReplayResult(plan_id=release.plan_id,state=ReplayState.INVALID,
                assumed_slippage_bps=release.assumptions.slippage_bps,
                assumed_all_in_cost_bps=release.assumptions.all_in_cost_bps,note=error).model_dump(mode="json")
            continue
        bars = tuple(sorted(merged.values(), key=lambda c:c.start_at))
        result = replay_plan(release,bars)
        row.candles = [c.model_dump(mode="json") for c in bars]
        row.result = result.model_dump(mode="json")
    db.flush()
    result = load_replays(db,symbol)
    db.commit()
    return result
