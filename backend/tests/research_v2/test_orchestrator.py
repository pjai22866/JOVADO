from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.domains.research_v2.contracts import TIMEFRAME_ORDER
from app.domains.research_v2.orchestrator import (
    MarketSessionState,
    ResearchOrchestrationRequest,
    ResearchSectionName,
    SectionCoverage,
    TradeSetupState,
    build_canonical_research_report,
)
from app.domains.research_v2.relative_strength import BenchmarkKind, BenchmarkSnapshot
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.main import app
from tests.research_v2.helpers import snapshot


def canonical_snapshot():
    closes = [100 + index * 0.25 + ((index % 7) - 3) * 0.05 for index in range(90)]
    return snapshot({timeframe: closes for timeframe in TIMEFRAME_ORDER})


def test_orchestrator_composes_one_deterministic_report_with_hard_gated_setup() -> None:
    canonical = canonical_snapshot()
    request = ResearchOrchestrationRequest(
        snapshot=canonical,
        market_session_state=MarketSessionState.CLOSED,
    )

    first = build_canonical_research_report(request)
    second = build_canonical_research_report(request)

    assert first == second
    assert first.report_id == second.report_id
    assert first.snapshot_id == canonical.snapshot_id
    assert first.exchange_session_date == canonical.exchange_session_date
    assert tuple(item.timeframe for item in first.timeframe_coverage) == TIMEFRAME_ORDER
    assert tuple(item.name for item in first.sections) == tuple(ResearchSectionName)
    assert first.trade_setup.state in TradeSetupState
    assert first.trade_setup.strategy == "HTF_SUPPORT_1H_SWEEP_15M_RETEST"
    assert len(first.trade_setup.gates) == 8
    assert first.trade_setup.entry_ready is False
    assert "score" not in first.trade_setup.model_dump()
    assert first.trade_setup.trade_authorization is False
    assert first.trade_authorization is False
    assert first.reports.context_verdicts.snapshot_id == canonical.snapshot_id
    assert first.reports.context_verdicts.trade_authorization is False
    assert first.reports.multi_timeframe_context.snapshot_id == canonical.snapshot_id
    assert first.reports.multi_timeframe_context.trade_authorization is False
    assert first.strategy_registry.snapshot_id == canonical.snapshot_id
    assert tuple(lane.timeframe.value for lane in first.strategy_registry.lanes) == ("D", "1H", "15m")
    assert first.strategy_registry.trade_authorization is False


def test_orchestrator_reuses_dependency_reports_and_marks_missing_context() -> None:
    report = build_canonical_research_report(
        ResearchOrchestrationRequest(snapshot=canonical_snapshot())
    )
    reports = report.reports

    assert reports.support_resistance.structure_report_id == reports.market_structure.report_id
    assert reports.liquidity.structure_report_id == reports.market_structure.report_id
    assert reports.liquidity.level_report_id == reports.support_resistance.report_id
    assert reports.order_blocks.structure_report_id == reports.market_structure.report_id
    assert reports.order_blocks.fvg_report_id == reports.fair_value_gaps.report_id
    assert reports.order_blocks.liquidity_report_id == reports.liquidity.report_id
    assert reports.candle_confirmation.order_block_report_id == reports.order_blocks.report_id
    assert reports.delivery_volume.structure_report_id == reports.market_structure.report_id

    sections = {item.name: item for item in report.sections}
    assert sections[ResearchSectionName.DELIVERY_VOLUME].coverage == SectionCoverage.PARTIAL
    assert sections[ResearchSectionName.RELATIVE_STRENGTH].coverage == SectionCoverage.NOT_PROVIDED
    assert sections[ResearchSectionName.MARKET_REGIME].coverage == SectionCoverage.NOT_PROVIDED
    assert sections[ResearchSectionName.FNO_CONTEXT].coverage == SectionCoverage.NOT_PROVIDED
    assert sections[ResearchSectionName.SEASONALITY].coverage == SectionCoverage.NOT_PROVIDED
    assert sections[ResearchSectionName.CORPORATE_EVENTS].coverage == SectionCoverage.NOT_PROVIDED
    assert reports.relative_strength is None
    assert reports.market_regime is None
    assert reports.fno_context is None
    assert reports.seasonality is None
    assert reports.corporate_events is None
    assert any(flag.startswith("supplemental_context_missing:") for flag in report.quality_flags)


def test_orchestrator_rejects_benchmark_from_a_different_as_of() -> None:
    canonical = canonical_snapshot()
    mismatched = build_canonical_snapshot(
        instrument=canonical.instrument,
        as_of=canonical.as_of + timedelta(minutes=15),
        exchange_session_date=canonical.exchange_session_date,
        timeframes=canonical.timeframes,
    )

    with pytest.raises(ValidationError, match="canonical target as_of"):
        ResearchOrchestrationRequest(
            snapshot=canonical,
            market_benchmark=BenchmarkSnapshot(
                kind=BenchmarkKind.MARKET,
                snapshot=mismatched,
            ),
        )


def test_orchestrator_api_returns_the_canonical_report() -> None:
    canonical = canonical_snapshot()
    response = TestClient(app).post(
        "/api/v1/research-v2/report",
        json={
            "snapshot": canonical.model_dump(mode="json"),
            "market_session_state": MarketSessionState.CLOSED.value,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["snapshot_id"] == canonical.snapshot_id
    assert payload["exchange_session_date"] == canonical.exchange_session_date.isoformat()
    assert payload["trade_setup"]["state"] in {item.value for item in TradeSetupState}
    assert payload["trade_setup"]["strategy"] == "HTF_SUPPORT_1H_SWEEP_15M_RETEST"
    assert payload["trade_setup"]["entry_ready"] is False
    assert payload["trade_authorization"] is False
