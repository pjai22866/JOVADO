from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import DataStatus, MarketTimeframe, TIMEFRAME_ORDER
from app.domains.research_v2.volatility_risk import (
    RangeState,
    RewardFeasibility,
    RiskDirection,
    RiskScenario,
    StopDistanceState,
    VolatilityHistoryTier,
    VolatilityRegime,
    analyze_timeframe_volatility_risk,
    analyze_volatility_risk,
    evaluate_risk_scenario,
)
from app.main import app
from tests.research_v2.helpers import frame, snapshot


def _scenario(
    *,
    direction: RiskDirection = RiskDirection.LONG,
    invalidation: float = 98,
    objective: float | None = 106,
) -> RiskScenario:
    return RiskScenario(
        scenario_id="daily-pullback",
        timeframe=MarketTimeframe.DAILY,
        direction=direction,
        entry_price=Decimal("100"),
        structural_invalidation_price=Decimal(str(invalidation)),
        objective_price=None if objective is None else Decimal(str(objective)),
        reference_level_id="support-zone-1",
    )


def test_true_range_and_atr_include_a_confirmed_gap() -> None:
    base = frame(MarketTimeframe.DAILY, [100.0] * 40, half_range=1)
    candles = list(base.confirmed_candles)
    candles[-1] = candles[-1].model_copy(
        update={
            "open": Decimal("105"),
            "high": Decimal("106"),
            "low": Decimal("104"),
            "close": Decimal("105"),
        }
    )
    changed = base.model_copy(update={"confirmed_candles": tuple(candles)})

    result = analyze_timeframe_volatility_risk(changed)

    assert result.current_true_range == Decimal("6.0000")
    assert result.atr14 is not None and result.atr14 > Decimal("2")
    assert result.gap_risk.current_gap_pct == Decimal("5.0000")
    assert result.gap_risk.current_gap_atr is not None


def test_extreme_atr_percentile_and_range_shock_are_separate() -> None:
    base = frame(MarketTimeframe.DAILY, [100.0] * 80, half_range=0.5)
    candles = list(base.confirmed_candles)
    candles[-1] = candles[-1].model_copy(
        update={"high": Decimal("110"), "low": Decimal("90")}
    )
    changed = base.model_copy(update={"confirmed_candles": tuple(candles)})

    result = analyze_timeframe_volatility_risk(changed)

    assert result.volatility_regime == VolatilityRegime.EXTREME
    assert result.atr_percent_percentile == Decimal("100.0000")
    assert result.range_state == RangeState.SHOCK
    assert result.range_baseline_median == Decimal("1.0000")


def test_atr_percent_is_price_normalized() -> None:
    low_price = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, [100.0] * 40, half_range=1)
    )
    high_price = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, [1000.0] * 40, half_range=10)
    )

    assert low_price.atr_percent == high_price.atr_percent
    assert low_price.atr14 != high_price.atr14


def test_realized_volatility_is_per_bar_and_not_directional() -> None:
    closes = [100 + (((-1) ** index) * index / 10) for index in range(40)]
    result = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, closes)
    )

    assert result.realized_observations == 20
    assert result.realized_volatility_per_bar_pct is not None
    assert result.realized_volatility_per_bar_pct > 0


def test_minimum_atr_history_supports_new_listing_with_limited_regime() -> None:
    result = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, [100.0] * 14)
    )

    assert result.status == DataStatus.READY
    assert result.history_tier == VolatilityHistoryTier.MINIMAL
    assert result.volatility_regime == VolatilityRegime.HISTORY_LIMITED
    assert "volatility_regime_history_limited" in result.quality_flags


def test_less_than_atr_warmup_is_insufficient() -> None:
    result = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, [100.0] * 13)
    )

    assert result.status == DataStatus.INSUFFICIENT_DATA
    assert result.atr14 is None


def test_developing_range_is_preview_only() -> None:
    confirmed = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, [100.0] * 40)
    )
    with_live = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, [100.0] * 40, developing_close=106)
    )

    assert with_live.model_copy(update={"developing_pulse": None}) == confirmed
    assert with_live.developing_pulse is not None
    assert with_live.developing_pulse.provisional_true_range_atr is not None
    assert with_live.developing_pulse.decision_eligible is False


def test_long_structure_stop_gets_atr_buffer_and_reward_math() -> None:
    timeframe = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, [100.0] * 40, half_range=1)
    )
    result = evaluate_risk_scenario(_scenario(), timeframe)

    assert result.buffered_stop_price == Decimal("97.5000")
    assert result.risk_per_unit == Decimal("2.5000")
    assert result.risk_atr == Decimal("1.2500")
    assert result.stop_distance_state == StopDistanceState.WITHIN_CONFIGURED_RANGE
    assert result.reward_to_risk == Decimal("2.4000")
    assert result.reward_feasibility == RewardFeasibility.AT_LEAST_TWO_R
    assert result.position_size_denominator == result.risk_per_unit


def test_short_scenario_uses_buffer_above_invalidation() -> None:
    timeframe = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, [100.0] * 40, half_range=1)
    )
    result = evaluate_risk_scenario(
        _scenario(direction=RiskDirection.SHORT, invalidation=102, objective=94),
        timeframe,
    )

    assert result.buffered_stop_price == Decimal("102.5000")
    assert result.reward_to_risk == Decimal("2.4000")


@pytest.mark.parametrize(
    ("invalidation", "expected"),
    [
        (99.9, StopDistanceState.TOO_TIGHT_FOR_NORMAL_NOISE),
        (96, StopDistanceState.WIDE),
        (92, StopDistanceState.EXTREME),
    ],
)
def test_stop_distance_states_are_explicit(invalidation, expected) -> None:
    timeframe = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, [100.0] * 40, half_range=1)
    )
    result = evaluate_risk_scenario(_scenario(invalidation=invalidation), timeframe)
    assert result.stop_distance_state == expected


def test_missing_objective_does_not_invent_a_target() -> None:
    timeframe = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, [100.0] * 40, half_range=1)
    )
    result = evaluate_risk_scenario(_scenario(objective=None), timeframe)

    assert result.reward_per_unit is None
    assert result.reward_to_risk is None
    assert result.reward_feasibility == RewardFeasibility.OBJECTIVE_NOT_SUPPLIED


def test_scenario_direction_geometry_is_validated() -> None:
    with pytest.raises(ValueError, match="below entry"):
        _scenario(invalidation=101)


def test_scenario_on_unavailable_timeframe_stays_unavailable() -> None:
    unavailable = analyze_timeframe_volatility_risk(
        frame(MarketTimeframe.DAILY, [100.0] * 5)
    )
    result = evaluate_risk_scenario(_scenario(), unavailable)

    assert result.status == DataStatus.INSUFFICIENT_DATA
    assert result.stop_distance_state == StopDistanceState.UNAVAILABLE
    assert result.buffered_stop_price is None


def test_api_is_deterministic_and_has_no_score_confidence_or_trade_call() -> None:
    canonical = snapshot({timeframe: [100.0] * 40 for timeframe in TIMEFRAME_ORDER})
    scenario = _scenario()
    first = analyze_volatility_risk(canonical, (scenario,))
    assert first == analyze_volatility_risk(canonical, (scenario,))

    response = TestClient(app).post(
        "/api/v1/research-v2/volatility-risk",
        json={
            "snapshot": canonical.model_dump(mode="json"),
            "scenarios": [scenario.model_dump(mode="json")],
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-volatility-risk-1.0.0"
    serialized = str(payload).lower()
    assert "score" not in serialized and "confidence" not in serialized
    assert payload["trade_authorization"] is False


def test_clean_room_module_has_no_inherited_analysis_import() -> None:
    source = (
        Path(__file__).parents[2] / "app/domains/research_v2/volatility_risk.py"
    ).read_text(encoding="utf-8")
    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
