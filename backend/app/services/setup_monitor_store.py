from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models.setup_monitor import SetupMonitorEvent, SetupMonitorState
from app.domains.research_v2.setup_monitor import (
    SetupMonitorObservation,
    SetupMonitorResult,
    SetupMonitorTransition,
    compare_monitor_observation,
)


def load_last_observation(db: Session, symbol: str) -> SetupMonitorObservation | None:
    row = db.get(SetupMonitorState, symbol.strip().upper())
    if row is None:
        return None
    return SetupMonitorObservation.model_validate(row.observation)


def record_observation(
    db: Session,
    observation: SetupMonitorObservation,
    *,
    observed_at: datetime | None = None,
) -> SetupMonitorResult:
    # Serialize competing browser/background observations, including the first insert.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:symbol))"), {"symbol": observation.symbol})
    previous = load_last_observation(db, observation.symbol)
    if previous is not None and previous.as_of > observation.as_of:
        return SetupMonitorResult(observation=previous, transition=compare_monitor_observation(previous, previous), latest_report_id=previous.report_id, refreshed_report=False)
    transition = compare_monitor_observation(previous, observation)
    row = db.get(SetupMonitorState, observation.symbol)
    if row is None:
        row = SetupMonitorState(symbol=observation.symbol)
        db.add(row)
    row.report_id = observation.report_id
    row.snapshot_id = observation.snapshot_id
    row.fingerprint = observation.fingerprint
    row.overall_state = observation.overall_state.value
    row.observation = observation.model_dump(mode="json")
    row.last_seen_at = observed_at or observation.observed_at

    if transition.changed and db.get(SetupMonitorEvent, transition.transition_id) is None:
        db.add(
            SetupMonitorEvent(
                transition_id=transition.transition_id,
                symbol=transition.symbol,
                report_id=transition.report_id,
                previous_report_id=transition.previous_report_id,
                previous_state=transition.previous_state.value if transition.previous_state else None,
                current_state=transition.current_state.value,
                transition_kind=transition.kind.value,
                alert_eligible=transition.alert_eligible,
                observed_at=observation.observed_at,
                payload=transition.model_dump(mode="json"),
            )
        )
    db.commit()
    return SetupMonitorResult(observation=observation, transition=transition, latest_report_id=observation.report_id)


def list_recent_events(db: Session, symbol: str, limit: int = 100, offset: int = 0) -> tuple[SetupMonitorTransition, ...]:
    rows = db.scalars(
        select(SetupMonitorEvent)
        .where(SetupMonitorEvent.symbol == symbol.strip().upper())
        .order_by(SetupMonitorEvent.observed_at.desc())
        .limit(max(1, min(limit, 100)))
        .offset(max(0, offset))
    ).all()
    return tuple(SetupMonitorTransition.model_validate({**row.payload, "observed_at": row.observed_at}) for row in rows)
