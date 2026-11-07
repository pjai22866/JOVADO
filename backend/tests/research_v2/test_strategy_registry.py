from app.domains.research_v2.contracts import MarketTimeframe, TIMEFRAME_ORDER
from app.domains.research_v2.orchestrator import (
    ResearchOrchestrationRequest,
    build_canonical_research_report,
)
from app.domains.research_v2.strategy_registry import (
    FAMILY_ORDER,
    LANE_ORDER,
    StrategyFamily,
)
from tests.research_v2.helpers import snapshot


def _report():
    closes = [100 + index * 0.25 + ((index % 7) - 3) * 0.05 for index in range(90)]
    canonical = snapshot({timeframe: closes for timeframe in TIMEFRAME_ORDER})
    return build_canonical_research_report(
        ResearchOrchestrationRequest(snapshot=canonical)
    )


def _keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {key for child in value.values() for key in _keys(child)}
    if isinstance(value, (list, tuple)):
        return {key for child in value for key in _keys(child)}
    return set()


def test_registry_is_deterministic_and_uses_three_canonical_lanes() -> None:
    first = _report().strategy_registry
    second = _report().strategy_registry

    assert first == second
    assert tuple(lane.timeframe for lane in first.lanes) == LANE_ORDER
    assert tuple(item.family for item in first.lanes[0].candidates) == FAMILY_ORDER
    assert tuple(item.family for item in first.lanes[1].candidates) == FAMILY_ORDER
    assert tuple(item.family for item in first.lanes[2].candidates) == FAMILY_ORDER
    assert first.trade_authorization is False
    assert all("score" not in key.lower() for key in _keys(first.model_dump(mode="json")))


def test_registry_keeps_non_ready_price_geometry_locked() -> None:
    registry = _report().strategy_registry

    for lane in registry.lanes:
        assert lane.ready_count == sum(item.entry_ready for item in lane.candidates)
        for candidate in lane.candidates:
            released = (
                candidate.plan.entry_price,
                candidate.plan.structural_invalidation_price,
                candidate.plan.buffered_stop_price,
                candidate.plan.target_price,
                candidate.plan.risk_per_share,
                candidate.plan.reward_to_risk,
            )
            if not candidate.entry_ready:
                assert all(item is None for item in released)


def test_opening_range_and_vwap_are_explicitly_intraday_only() -> None:
    registry = _report().strategy_registry
    intraday_only = {
        StrategyFamily.OPENING_RANGE_RETEST,
        StrategyFamily.VWAP_RECLAIM,
    }

    for lane in registry.lanes:
        selected = [item for item in lane.candidates if item.family in intraday_only]
        assert len(selected) == 2
        if lane.timeframe in (MarketTimeframe.DAILY, MarketTimeframe.HOURLY):
            assert all(item.state.value == "UNAVAILABLE" for item in selected)
        else:
            assert all(item.state.value != "UNAVAILABLE" for item in selected)


def test_registry_lineage_reuses_the_canonical_evidence_reports() -> None:
    report = _report()
    reports = report.reports

    assert report.strategy_registry.snapshot_id == report.snapshot_id
    assert report.strategy_registry.dependency_report_ids == (
        reports.trend.report_id,
        reports.rsi_momentum.report_id,
        reports.velocity.report_id,
        reports.market_structure.report_id,
        reports.support_resistance.report_id,
        reports.liquidity.report_id,
        reports.candle_formations.report_id,
        reports.candle_confirmation.report_id,
        reports.volatility_risk.report_id,
    )


def test_released_candidate_rejects_wrong_direction_or_inconsistent_risk():
    import pytest
    from app.domains.research_v2.strategy_registry import StrategyCandidate
    base = _report().strategy_registry.lanes[0].candidates[0].model_dump(mode="json")
    base.update(direction="LONG", state="ENTRY_READY", entry_ready=True,
        plan=dict(entry_price="100", structural_invalidation_price="96", buffered_stop_price="95",
                  target_price="110", risk_per_share="5", reward_to_risk="2"))
    assert StrategyCandidate.model_validate(base).entry_ready
    for changes in ({"direction":"NEUTRAL"}, {"direction":"SHORT"},
                    {"plan":{**base['plan'],"risk_per_share":"4"}},
                    {"plan":{**base['plan'],"reward_to_risk":"3"}}):
        with pytest.raises(ValueError):
            StrategyCandidate.model_validate({**base,**changes})
