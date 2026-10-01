"""Stateful, non-ordering monitor contracts for the multi-strategy registry."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import ContractModel, SnapshotStatus
from app.domains.research_v2.orchestrator import CanonicalResearchReport
from app.domains.research_v2.setup_htf_sweep_pullback import TradeSetupState
from app.domains.research_v2.strategy_registry import MultiStrategySetupReport, StrategyCandidate


class MonitorTransitionKind(StrEnum):
    INITIALIZED = "INITIALIZED"
    NO_CHANGE = "NO_CHANGE"
    STATE_CHANGED = "STATE_CHANGED"
    SETUP_CHANGED = "SETUP_CHANGED"


class MonitorLaneState(ContractModel):
    timeframe: str = Field(pattern=r"^(D|1H|15m)$")
    family: str | None = None
    candidate_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    direction: str | None = None
    state: TradeSetupState
    entry_ready: bool = False
    entry_price: str | None = None
    stop_price: str | None = None
    target_price: str | None = None
    next_confirmation: str | None = None
    headline: str | None = None
    confirmed_through: datetime | None = None


class LaneTransition(ContractModel):
    timeframe: str
    previous: MonitorLaneState | None = None
    current: MonitorLaneState
    kind: str
    reason: str


class SetupMonitorObservation(ContractModel):
    symbol: str = Field(min_length=1, max_length=128)
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    as_of: datetime
    observed_at: datetime
    status: SnapshotStatus
    overall_candidate_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    overall_family: str | None = None
    overall_timeframe: str | None = Field(default=None, pattern=r"^(D|1H|15m)$")
    overall_direction: str | None = None
    overall_state: TradeSetupState
    entry_ready: bool = False
    alert_eligible: bool = False
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    lanes: tuple[MonitorLaneState, ...]
    next_confirmation: str | None = None
    summary: str = Field(min_length=1, max_length=512)
    profile_name: str | None = None
    confirmation_timeframe: str | None = None
    entry_timeframe: str | None = None
    entry_mode: str | None = None
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_observation(self) -> "SetupMonitorObservation":
        if self.entry_ready != (self.overall_state == TradeSetupState.ENTRY_READY):
            raise ValueError("entry_ready must match overall_state")
        if self.alert_eligible and not self.entry_ready:
            raise ValueError("only an entry-ready transition can be alert eligible")
        if tuple(lane.timeframe for lane in self.lanes) != ("D", "1H", "15m"):
            raise ValueError("monitor lanes must use D, 1H, 15m order")
        return self


class SetupMonitorTransition(ContractModel):
    transition_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    symbol: str = Field(min_length=1, max_length=128)
    kind: MonitorTransitionKind
    previous_report_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    previous_state: TradeSetupState | None = None
    current_state: TradeSetupState
    changed: bool
    alert_eligible: bool
    message: str = Field(min_length=1, max_length=512)
    trade_authorization: Literal[False] = False
    observed_at: datetime | None = None
    analysis_as_of: datetime | None = None
    lane_changes: tuple[LaneTransition, ...] = ()


class SetupMonitorResult(ContractModel):
    observation: SetupMonitorObservation
    transition: SetupMonitorTransition
    latest_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    refreshed_report: bool = True
    trade_authorization: Literal[False] = False


def _candidate(lane) -> StrategyCandidate | None:
    candidate_id = lane.preferred_candidate_id or lane.focus_candidate_id
    return next((item for item in lane.candidates if item.candidate_id == candidate_id), None)


def _lane_observation(lane) -> MonitorLaneState:
    candidate = _candidate(lane)
    if candidate is None:
        return MonitorLaneState(timeframe=lane.timeframe.value, state=TradeSetupState.UNAVAILABLE)
    return MonitorLaneState(
        timeframe=lane.timeframe.value,
        family=candidate.family.value,
        candidate_id=candidate.candidate_id,
        direction=candidate.direction.value,
        state=candidate.state,
        entry_ready=candidate.entry_ready,
        entry_price=str(candidate.plan.entry_price) if candidate.plan.entry_price is not None else None,
        stop_price=str(candidate.plan.buffered_stop_price) if candidate.plan.buffered_stop_price is not None else None,
        target_price=str(candidate.plan.target_price) if candidate.plan.target_price is not None else None,
        next_confirmation=(candidate.pending_confirmations[0] if candidate.pending_confirmations else candidate.blockers[0] if candidate.blockers else None),
        headline=candidate.headline,
    )


def _lane_signature(lane: MonitorLaneState) -> tuple:
    # Candidate IDs contain snapshot IDs: identity must not change on every poll.
    return (lane.family, lane.direction, lane.state.value, lane.entry_price,
            lane.stop_price, lane.target_price, lane.next_confirmation, lane.headline)


def _stable_fingerprint(lanes: tuple[MonitorLaneState, ...], registry: MultiStrategySetupReport) -> str:
    preferred = next((lane for lane in lanes if lane.candidate_id == registry.overall_preferred_candidate_id), None)
    parts = [preferred.timeframe if preferred else "none"]
    parts.extend(
        ":".join(str(value or "") for value in (
            lane.timeframe, *_lane_signature(lane),
        ))
        for lane in lanes
    )
    return sha256("|".join(parts).encode("utf-8")).hexdigest()


def build_monitor_observation(report: CanonicalResearchReport, *, observed_at: datetime) -> SetupMonitorObservation:
    registry = report.strategy_registry
    coverage = {frame.timeframe.value: frame.confirmed_through for frame in report.timeframe_coverage}
    lanes = tuple(_lane_observation(lane).model_copy(update={
        "confirmed_through": coverage.get(lane.timeframe.value),
    }) for lane in registry.lanes)
    overall = next(
        (lane for lane in lanes if lane.candidate_id == registry.overall_preferred_candidate_id),
        next((lane for lane in lanes if lane.candidate_id is not None), None),
    )
    overall_state = overall.state if overall is not None else TradeSetupState.UNAVAILABLE
    next_confirmation = overall.next_confirmation if overall is not None else "No timeframe has a confirmed setup candidate."
    return SetupMonitorObservation(
        symbol=report.symbol,
        report_id=report.report_id,
        snapshot_id=report.snapshot_id,
        as_of=report.as_of,
        observed_at=observed_at,
        status=registry.status,
        overall_candidate_id=overall.candidate_id if overall else None,
        overall_family=overall.family if overall else None,
        overall_timeframe=overall.timeframe if overall else None,
        overall_direction=overall.direction if overall else None,
        overall_state=overall_state,
        entry_ready=overall_state == TradeSetupState.ENTRY_READY,
        alert_eligible=overall_state == TradeSetupState.ENTRY_READY,
        fingerprint=_stable_fingerprint(lanes, registry),
        lanes=lanes,
        next_confirmation=next_confirmation,
        summary=registry.summary,
        profile_name=registry.personal_profile.name,
        confirmation_timeframe=registry.personal_profile.confirmation_timeframe.value,
        entry_timeframe=registry.personal_profile.entry_timeframe.value,
        entry_mode=registry.personal_profile.entry_mode.value,
    )


def compare_monitor_observation(previous: SetupMonitorObservation | None, current: SetupMonitorObservation) -> SetupMonitorTransition:
    old_lanes = {lane.timeframe: lane for lane in previous.lanes} if previous else {}
    changes = []
    for lane in current.lanes:
        old = old_lanes.get(lane.timeframe)
        if old is not None and _lane_signature(old) == _lane_signature(lane):
            continue
        kind = ("INITIALIZED" if old is None else "SETUP_CHANGED"
                if (old.family, old.direction) != (lane.family, lane.direction)
                else "STATE_CHANGED" if old.state != lane.state else "LEVELS_OR_EVIDENCE_CHANGED")
        changes.append(LaneTransition(timeframe=lane.timeframe, previous=old, current=lane,
            kind=kind, reason=lane.headline or lane.next_confirmation or "No confirmed setup available."))
    if previous is None:
        kind = MonitorTransitionKind.INITIALIZED
        changed = True
        message = f"Monitoring started for {current.symbol}; current state is {current.overall_state.value}."
    elif not changes and previous.overall_timeframe == current.overall_timeframe:
        kind = MonitorTransitionKind.NO_CHANGE
        changed = False
        message = f"No setup-state change for {current.symbol}."
    elif (previous.overall_family, previous.overall_timeframe, previous.overall_direction) == (current.overall_family, current.overall_timeframe, current.overall_direction):
        kind = MonitorTransitionKind.STATE_CHANGED
        changed = True
        message = f"{current.symbol}: updated {', '.join(change.timeframe for change in changes)}. See timeframe history for details."
    else:
        kind = MonitorTransitionKind.SETUP_CHANGED
        changed = True
        message = f"{current.symbol} changed its preferred setup or timeframe."

    transition_id = sha256("|".join((
        current.symbol, previous.report_id if previous else "initial", current.report_id,
        kind.value, current.fingerprint,
    )).encode("utf-8")).hexdigest()
    return SetupMonitorTransition(
        transition_id=transition_id,
        symbol=current.symbol,
        kind=kind,
        previous_report_id=previous.report_id if previous else None,
        report_id=current.report_id,
        previous_state=previous.overall_state if previous else None,
        current_state=current.overall_state,
        changed=changed,
        alert_eligible=changed and current.alert_eligible,
        message=message,
        observed_at=current.observed_at,
        analysis_as_of=current.as_of,
        lane_changes=tuple(changes),
    )
