from datetime import datetime, timedelta, timezone

from app.domains.research_v2.contracts import TIMEFRAME_ORDER
from app.domains.research_v2.orchestrator import ResearchOrchestrationRequest, build_canonical_research_report
from app.domains.research_v2.setup_monitor import MonitorTransitionKind, build_monitor_observation, compare_monitor_observation
from tests.research_v2.helpers import snapshot
from app.domains.research_v2.setup_htf_sweep_pullback import TradeSetupState


def _report():
    closes = [100 + index * 0.25 + ((index % 7) - 3) * 0.05 for index in range(90)]
    return build_canonical_research_report(
        ResearchOrchestrationRequest(snapshot=snapshot({timeframe: closes for timeframe in TIMEFRAME_ORDER}))
    )


def test_monitor_has_daily_hourly_and_intraday_lanes_and_initial_event() -> None:
    report = _report()
    observation = build_monitor_observation(report, observed_at=datetime.now(timezone.utc))
    transition = compare_monitor_observation(None, observation)

    assert tuple(item.timeframe for item in observation.lanes) == ("D", "1H", "15m")
    assert transition.kind == MonitorTransitionKind.INITIALIZED
    assert transition.changed is True
    assert transition.trade_authorization is False


def test_monitor_does_not_duplicate_events_when_only_a_new_report_id_arrives() -> None:
    report = _report()
    now = datetime.now(timezone.utc)
    previous = build_monitor_observation(report, observed_at=now)
    current = previous.model_copy(update={
        "report_id": "a" * 64,
        "snapshot_id": "b" * 64,
        "as_of": now + timedelta(minutes=1),
        "observed_at": now + timedelta(minutes=1),
    })
    transition = compare_monitor_observation(previous, current)

    assert transition.kind == MonitorTransitionKind.NO_CHANGE
    assert transition.changed is False
    assert transition.alert_eligible is False


def test_monitor_alert_eligibility_is_reserved_for_entry_ready() -> None:
    report = _report()
    observation = build_monitor_observation(report, observed_at=datetime.now(timezone.utc))

    assert observation.alert_eligible is observation.entry_ready
    assert observation.trade_authorization is False


def test_only_changed_timeframe_gets_history_and_saved_levels_are_immutable():
    before = build_monitor_observation(_report(), observed_at=datetime.now(timezone.utc))
    changed = before.lanes[1].model_copy(update={"state": TradeSetupState.INVALIDATED, "stop_price": "91.25"})
    after = before.model_copy(update={"lanes": (before.lanes[0], changed, before.lanes[2])})
    result = compare_monitor_observation(before, after)
    assert [item.timeframe for item in result.lane_changes] == ["1H"]
    assert result.lane_changes[0].previous == before.lanes[1]
    assert result.lane_changes[0].current.stop_price == "91.25"
    assert result.observed_at == after.observed_at
    assert result.lane_changes[0].current.confirmed_through == before.lanes[1].confirmed_through


def test_snapshot_candidate_id_changes_do_not_create_false_history():
    before = build_monitor_observation(_report(), observed_at=datetime.now(timezone.utc))
    after = before.model_copy(update={
        "lanes": tuple(lane.model_copy(update={"candidate_id": "c" * 64}) for lane in before.lanes),
        "overall_candidate_id": "c" * 64, "fingerprint": "d" * 64,
    })
    result = compare_monitor_observation(before, after)
    assert not result.changed
    assert not result.lane_changes


def test_level_change_is_not_labelled_as_state_transition():
    before = build_monitor_observation(_report(), observed_at=datetime.now(timezone.utc))
    lane = before.lanes[2].model_copy(update={"target_price": "120"})
    after = before.model_copy(update={"lanes": (*before.lanes[:2], lane)})
    result = compare_monitor_observation(before, after)
    assert result.lane_changes[0].kind == "LEVELS_OR_EVIDENCE_CHANGED"
    assert result.lane_changes[0].previous.state == result.lane_changes[0].current.state


def test_legacy_event_payload_still_loads():
    from app.domains.research_v2.setup_monitor import SetupMonitorTransition
    observation = build_monitor_observation(_report(), observed_at=datetime.now(timezone.utc))
    payload = compare_monitor_observation(None, observation).model_dump(exclude={"observed_at", "analysis_as_of", "lane_changes"})
    restored = SetupMonitorTransition.model_validate(payload)
    assert restored.lane_changes == ()
    assert restored.observed_at is None
