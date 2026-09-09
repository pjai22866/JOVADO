from pathlib import Path

from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import MarketTimeframe, TIMEFRAME_ORDER
from app.domains.research_v2.velocity import (
    PathQuality,
    VelocityChange,
    VelocityDirection,
    VelocityPace,
    analyze_timeframe_velocity,
    analyze_velocity,
)
from app.main import app
from tests.research_v2.helpers import frame, snapshot


def test_clean_directional_path_reports_up_and_efficient() -> None:
    closes = [100.0 + (index * 0.3) for index in range(50)]

    result = analyze_timeframe_velocity(frame(MarketTimeframe.DAILY, closes))

    assert result.direction == VelocityDirection.UP
    assert result.pace in {VelocityPace.SLOW, VelocityPace.MODERATE}
    assert result.path_quality == PathQuality.EFFICIENT
    assert result.velocity_atr_per_bar is not None
    assert result.velocity_atr_per_bar > 0
    assert not result.trade_authorization


def test_zig_zag_path_is_choppy_even_when_net_change_is_small() -> None:
    closes = [100.0 if index % 2 == 0 else 101.0 for index in range(50)]

    result = analyze_timeframe_velocity(frame(MarketTimeframe.HOURLY, closes))

    assert result.direction == VelocityDirection.FLAT
    assert result.pace == VelocityPace.STALLED
    assert result.path_quality == PathQuality.CHOPPY


def test_recent_countermove_is_explicitly_reversing() -> None:
    closes = [100.0 + (index * 0.4) for index in range(47)]
    closes.extend([117.4, 116.4, 115.4])

    result = analyze_timeframe_velocity(frame(MarketTimeframe.DAILY, closes))

    assert result.change == VelocityChange.REVERSING


def test_developing_displacement_does_not_rewrite_confirmed_velocity() -> None:
    closes = [100.0 + (index * 0.3) for index in range(50)]
    confirmed = analyze_timeframe_velocity(frame(MarketTimeframe.DAILY, closes))
    live = analyze_timeframe_velocity(
        frame(MarketTimeframe.DAILY, closes, developing_close=135.0)
    )

    assert live.direction == confirmed.direction
    assert live.pace == confirmed.pace
    assert live.change == confirmed.change
    assert live.path_quality == confirmed.path_quality
    assert live.developing_pulse is not None
    assert not live.developing_pulse.decision_eligible


def test_short_history_is_not_converted_to_flat_velocity() -> None:
    result = analyze_timeframe_velocity(
        frame(MarketTimeframe.FIFTEEN_MINUTES, [100.0 + index for index in range(29)])
    )

    assert result.status == "INSUFFICIENT_DATA"
    assert result.direction is None
    assert result.pace is None


def test_velocity_report_and_api_expose_no_blended_score() -> None:
    closes = [100.0 + (index * 0.3) for index in range(50)]
    canonical = snapshot({timeframe: closes for timeframe in TIMEFRAME_ORDER})

    report = analyze_velocity(canonical)
    response = TestClient(app).post(
        "/api/v1/research-v2/velocity",
        json=canonical.model_dump(mode="json"),
    )

    assert report.status == "COMPLETE"
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-velocity-1.0.0"
    serialized = str(payload).lower()
    assert "score" not in serialized
    assert "confidence" not in serialized


def test_clean_room_module_does_not_import_inherited_analysis_engines() -> None:
    source = (Path(__file__).parents[2] / "app/domains/research_v2/velocity.py").read_text(
        encoding="utf-8"
    )

    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
