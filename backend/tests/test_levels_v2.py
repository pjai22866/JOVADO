import pandas as pd

from app.domains.chart_intelligence.levels_v2 import (
    ATR_INVALIDATION_MULTIPLIER,
    MIN_RISK_REWARD,
    _level_quality,
    _market_mode,
    _projection_targets,
    _rolling_clusters,
    _select,
    _timeframe_trade_plan,
)


def _frame(closes: list[float]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": [value - 0.25 for value in closes],
            "high": [value + 1.0 for value in closes],
            "low": [value - 1.0 for value in closes],
            "close": closes,
            "volume": [10_000.0] * len(closes),
        }
    )


def _zone(*, center: float, hierarchy: str, structural: float, strength: float) -> dict:
    return {
        "center": center,
        "lower": center - 1,
        "upper": center + 1,
        "role": "resistance",
        "state": "ACTIVE",
        "hierarchy": hierarchy,
        "distance_pct": abs(center - 100),
        "structural_score": structural,
        "strength_score": strength,
        "priority_score": strength - abs(center - 100),
    }


def test_current_rolling_high_is_visible_but_not_promoted_to_major_structure():
    frame = _frame([100 + index * 0.5 for index in range(90)])
    frame.loc[frame.index[-1], "high"] = 160

    resistance = [
        level
        for level in _rolling_clusters(frame, "1w", float(frame["close"].iloc[-1]))
        if level["role"] == "resistance"
    ]

    assert resistance
    assert resistance[-1]["confirmation_state"] == "DEVELOPING"
    assert resistance[-1]["hierarchy"] == "DEVELOPING"
    assert resistance[-1]["age_bars"] == 0


def test_old_weekly_extreme_is_confirmed_major_structure():
    closes = [100.0] * 90
    frame = _frame(closes)
    frame.loc[40, "high"] = 140
    frame.loc[frame.index[-1], "close"] = 110

    resistance = [
        level
        for level in _rolling_clusters(frame, "1w", 110)
        if level["role"] == "resistance" and level["center"] == 140
    ]

    assert resistance
    assert resistance[0]["confirmation_state"] == "CONFIRMED"
    assert resistance[0]["hierarchy"] == "MAJOR"


def test_tactical_and_major_resistance_are_selected_independently():
    tactical = _zone(center=102, hierarchy="TACTICAL", structural=18, strength=72)
    major = _zone(center=118, hierarchy="MAJOR", structural=86, strength=78)

    selected = _select([tactical, major], "resistance")

    assert selected["tactical"] is tactical
    assert selected["major"] is major
    assert selected["nearest"] is tactical


def test_price_discovery_uses_projections_that_are_not_called_resistance():
    frame = _frame([100 + index for index in range(80)])
    spot = float(frame["close"].iloc[-1])

    mode, _ = _market_mode(frame, spot, 2.0, {"major": None})
    projections = _projection_targets(spot, 2.0, mode)

    assert mode == "PRICE_DISCOVERY"
    assert [item["price"] for item in projections] == [181.0, 183.0, 185.0]
    assert all(item["kind"] == "VOLATILITY_PROJECTION" for item in projections)
    assert all(item["is_resistance"] is False for item in projections)


def test_timeframe_level_quality_exposes_seven_auditable_components():
    frame = _frame([100 + (index % 8) * 0.4 for index in range(90)])
    level = {
        "id": "1d-support-100",
        "timeframe": "1d",
        "center": 100.0,
        "lower": 99.5,
        "upper": 100.5,
        "role": "support",
        "hierarchy": "TACTICAL",
        "strength_score": 70,
        "distance_pct": 1.0,
        "windows": [20, 50, 75],
        "confirmations": 3,
        "confirmation_state": "CONFIRMED",
        "age_bars": 5,
        "source": "MULTI_WINDOW_EXTREME",
    }
    groups = {
        "1d": {"levels": [level]},
        "1w": {"levels": [{**level, "timeframe": "1w", "id": "1w-support-100"}]},
    }

    scored = _level_quality(level, frame, groups, float(frame["close"].iloc[-1]))

    assert set(scored["factors"]) == {
        "market_structure",
        "timeframe_confluence",
        "candle_reactions",
        "volume_confirmation",
        "freshness",
        "role_flip_history",
        "volatility_context",
    }
    assert scored["quality_score"] == scored["strength_score"]
    assert scored["quality_grade"] in {"VERY_STRONG", "STRONG", "VALID", "DEVELOPING"}
    assert scored["lifecycle"] in {"FRESH", "TESTED", "WEAKENING", "ROLE_FLIP", "BROKEN"}
    assert scored["atr_buffer"] > 0


def test_timeframe_trade_plan_requires_volume_and_releases_only_local_ready_levels():
    frame = _frame([108.0 + (index % 3) * 0.5 for index in range(60)])
    frame.loc[frame.index[-1], ["open", "high", "low", "close", "volume"]] = [108.2, 110.0, 107.6, 109.0, 25_000.0]
    support = {"lower": 107.0, "upper": 109.0, "quality_score": 78}
    resistance = {"lower": 120.0, "upper": 121.0, "quality_score": 74}
    groups = {"1d": {"nearest_support": support, "nearest_resistance": resistance}}
    bullish_analysis = {
        "1d": {
            "market_structure": {"status": "BULLISH"},
            "indicators": {"relative_volume": 1.5},
            "candlestick_patterns": [
                {"pattern": "BULLISH_PIN_BAR", "direction": "BULLISH", "context_validated": True}
            ],
        }
    }

    ready = _timeframe_trade_plan({"1d": frame}, groups, bullish_analysis)["1d"]
    waiting = _timeframe_trade_plan(
        {"1d": frame},
        groups,
        {"1d": {**bullish_analysis["1d"], "indicators": {"relative_volume": 0.8}}},
    )["1d"]

    assert ready["invalid_below"] < support["lower"]
    assert ready["bullish_above"] > resistance["upper"]
    assert ready["atr_buffer"] == round((support["lower"] - ready["invalid_below"]), 2)
    assert ATR_INVALIDATION_MULTIPLIER == 0.15
    assert ready["risk_reward"] >= MIN_RISK_REWARD
    assert ready["trade_readiness"] == "RECOMMENDED"
    assert ready["entry_state"] == "READY"
    assert ready["entry_reference"] == support["upper"]
    assert waiting["trade_readiness"] == "WATCH_ONLY"
    assert waiting["entry_state"] == "LOCKED"
    assert waiting["entry_reference"] is None
