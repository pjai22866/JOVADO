from app.domains.research_v2.contracts import (
    DataStatus,
    MarketTimeframe,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.multi_timeframe_context import (
    ContextGateName,
    ContextState,
    GateDisposition,
    build_multi_timeframe_context,
)
from app.domains.research_v2.orchestrator import (
    ResearchOrchestrationRequest,
    build_canonical_research_report,
)
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.domains.research_v2.volatility_risk import VolatilityRegime
from tests.research_v2.helpers import snapshot


def _canonical_snapshot():
    closes = [100 + index * 0.25 + ((index % 7) - 3) * 0.05 for index in range(90)]
    return snapshot({timeframe: closes for timeframe in TIMEFRAME_ORDER})


def _inputs(report):
    reports = report.reports
    return {
        "trend": reports.trend,
        "rsi_momentum": reports.rsi_momentum,
        "velocity": reports.velocity,
        "structure": reports.market_structure,
        "levels": reports.support_resistance,
        "liquidity": reports.liquidity,
        "fair_value_gaps": reports.fair_value_gaps,
        "order_blocks": reports.order_blocks,
        "candle_confirmation": reports.candle_confirmation,
        "volatility_risk": reports.volatility_risk,
        "context_verdicts": reports.context_verdicts,
        "relative_strength": reports.relative_strength,
        "market_regime": reports.market_regime,
        "seasonality": reports.seasonality,
        "corporate_events": reports.corporate_events,
    }


def test_context_is_deterministic_complete_and_never_authorizes_a_trade() -> None:
    canonical = build_canonical_research_report(
        ResearchOrchestrationRequest(snapshot=_canonical_snapshot())
    )

    first = build_multi_timeframe_context(**_inputs(canonical))
    second = build_multi_timeframe_context(**_inputs(canonical))

    assert first == second
    assert first.trade_authorization is False
    assert tuple(item.timeframe for item in first.timeframes) == TIMEFRAME_ORDER
    assert all(item.trade_authorization is False for item in first.timeframes)
    assert all(
        tuple(gate.name for gate in item.gates) == tuple(ContextGateName)
        for item in first.timeframes
    )
    assert all(item.state != ContextState.INSUFFICIENT_DATA for item in first.timeframes)
    assert "score" not in first.model_dump(mode="json")


def test_missing_monthly_history_only_marks_monthly_context_insufficient() -> None:
    canonical = _canonical_snapshot()
    unavailable_monthly = TimeframeSnapshot(
        timeframe=MarketTimeframe.MONTHLY,
        status=DataStatus.INSUFFICIENT_DATA,
        reason="new listing has no confirmed monthly history",
    )
    partial_snapshot = build_canonical_snapshot(
        instrument=canonical.instrument,
        as_of=canonical.as_of,
        exchange_session_date=canonical.exchange_session_date,
        timeframes=(unavailable_monthly, *canonical.timeframes[1:]),
    )

    report = build_canonical_research_report(
        ResearchOrchestrationRequest(snapshot=partial_snapshot)
    )
    contexts = report.reports.multi_timeframe_context.timeframes

    assert contexts[0].state == ContextState.INSUFFICIENT_DATA
    assert contexts[0].status == DataStatus.INSUFFICIENT_DATA
    assert all(item.status == DataStatus.READY for item in contexts[1:])


def test_extreme_volatility_is_a_hard_block_not_an_offsettable_score() -> None:
    canonical = build_canonical_research_report(
        ResearchOrchestrationRequest(snapshot=_canonical_snapshot())
    )
    risk = canonical.reports.volatility_risk
    daily_index = TIMEFRAME_ORDER.index(MarketTimeframe.DAILY)
    daily = risk.timeframes[daily_index].model_copy(
        update={"volatility_regime": VolatilityRegime.EXTREME}
    )
    risk_frames = list(risk.timeframes)
    risk_frames[daily_index] = daily
    inputs = _inputs(canonical)
    inputs["volatility_risk"] = risk.model_copy(update={"timeframes": tuple(risk_frames)})

    result = build_multi_timeframe_context(**inputs)
    daily_context = result.timeframes[daily_index]
    risk_gate = next(
        gate for gate in daily_context.gates if gate.name == ContextGateName.RISK
    )

    assert risk_gate.disposition == GateDisposition.BLOCK
    assert daily_context.state == ContextState.AVOID
    assert daily_context.blockers == (risk_gate.headline,)


def test_context_rejects_mixed_snapshot_lineage() -> None:
    canonical = build_canonical_research_report(
        ResearchOrchestrationRequest(snapshot=_canonical_snapshot())
    )
    inputs = _inputs(canonical)
    inputs["rsi_momentum"] = canonical.reports.rsi_momentum.model_copy(
        update={"snapshot_id": "0" * 64}
    )

    try:
        build_multi_timeframe_context(**inputs)
    except ValueError as exc:
        assert "share one snapshot" in str(exc)
    else:
        raise AssertionError("mixed snapshot lineage should be rejected")
