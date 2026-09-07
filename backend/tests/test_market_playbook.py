from __future__ import annotations

import pandas as pd

from app.domains.chart_intelligence.market_playbook import (
    _breakout_phase,
    _build_pullback_model,
    build_market_playbook,
)
from app.engines.research import trend_analyzer


def _frame(closes: list[float]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.date_range("2026-08-01", periods=len(closes), freq="D", tz="Asia/Kolkata"),
            "open": [value - 0.2 for value in closes],
            "high": [value + 1.0 for value in closes],
            "low": [value - 1.0 for value in closes],
            "close": closes,
            "volume": [10_000.0] * len(closes),
        }
    )


def _order_block(
    *,
    direction: str,
    timeframe: str,
    low: float,
    high: float,
    recency: int = 2,
) -> dict:
    return {
        "direction": direction,
        "timeframe": timeframe,
        "low": low,
        "high": high,
        "midpoint": (low + high) / 2,
        "origin_at": "2026-08-05T15:30:00+05:30",
        "recency_bars": recency + 2,
        "source_event": {
            "type": "bos",
            "ref_price": 101.0,
            "recency_bars": recency,
            "confirmed_at": "2026-08-07T15:30:00+05:30",
        },
        "lifecycle": "FRESH",
        "retest_count": 0,
        "first_retest_at": None,
        "last_retest_at": None,
        "invalidated_at": None,
        "premium_discount": "premium" if direction == "bearish" else "discount",
        "imbalance": None,
    }


def test_liquidity_sweep_exposes_exact_dates_candles_and_invalidation(monkeypatch):
    frame = _frame([100, 102, 99, 96, 97, 106, 107, 108])
    frame.loc[1, ["open", "high", "low", "close"]] = [102, 105, 101, 102]
    frame.loc[3, "close"] = 96
    monkeypatch.setattr(
        trend_analyzer,
        "_liq_sweep_walk",
        lambda _frame, _timeframe: {
            "n_bars": len(frame),
            "events": [
                {
                    "side": "high",
                    "direction": "bearish",
                    "ref_price": 103.0,
                    "sweep_bar": 1,
                    "bar": 3,
                    "is_equal_pool": True,
                }
            ],
        },
    )
    monkeypatch.setattr(trend_analyzer, "_ms_walk", lambda _frame: {})
    monkeypatch.setattr(trend_analyzer, "_pd_midpoint", lambda _walk: None)

    result = trend_analyzer._check_liquidity_sweeps(frame, "1d")
    event = result["latest_sweep_high"]

    assert result["status"] == "neutral"
    assert event["lifecycle"] == "INVALIDATED"
    assert event["sweep_at"].startswith("2026-08-02")
    assert event["confirmed_at"].startswith("2026-08-04")
    assert event["invalidated_at"].startswith("2026-08-06")
    assert event["sweep_candle"]["high"] == 105.0
    assert event["confirmation_candle"]["trigger"] == 101.0
    assert event["penetration"] == 2.0


def test_order_block_lifecycle_is_closed_candle_retested_then_invalidated():
    frame = _frame([100, 104, 108, 105, 109, 94])
    frame.loc[3, ["low", "high", "close"]] = [98, 104, 103]

    lifecycle = trend_analyzer._ob_lifecycle(
        frame,
        direction="up",
        source_event_bar=2,
        low=95,
        high=100,
    )

    assert lifecycle["lifecycle"] == "INVALIDATED"
    assert lifecycle["retest_count"] == 1
    assert lifecycle["first_retest_at"].startswith("2026-08-04")
    assert lifecycle["invalidated_at"].startswith("2026-08-06")


def test_playbook_prefers_nearest_active_higher_timeframe_supply():
    frames = {"1h": _frame([98.0] * 30 + [100.0]), "1d": _frame([95.0] * 30 + [100.0])}
    timeframes = {
        "1h": {
            "order_blocks": {
                "bullish_obs": [_order_block(direction="bullish", timeframe="1h", low=94, high=97)],
                "bearish_obs": [_order_block(direction="bearish", timeframe="1h", low=101, high=103)],
            },
            "indicators": {"ema": {"20": 96}},
        },
        "1d": {
            "order_blocks": {
                "bullish_obs": [_order_block(direction="bullish", timeframe="1d", low=92, high=96)],
                "bearish_obs": [_order_block(direction="bearish", timeframe="1d", low=105, high=110)],
            },
            "indicators": {"ema": {"20": 98}},
        },
    }
    professional_levels = {
        "price_plan": {
            "market_mode": "BREAKOUT",
            "market_mode_reason": "Fixture breakout",
            "execution_support_zone": {"lower": 92, "upper": 97},
            "major_resistance_zone": {"lower": 104, "upper": 111},
        },
        "timeframe_trade_map": {
            "1h": {
                "trade_readiness": "WATCH_ONLY",
                "bullish_above": 103.5,
                "resistance_zone": {"lower": 101, "upper": 103},
            }
        },
    }

    report = build_market_playbook(frames, timeframes, professional_levels)
    hourly = report["order_block_map"]["1h"]

    assert hourly["recommended_route"] == "WAIT_FOR_ACCEPTANCE"
    assert hourly["breakout_phase"] == "CANDIDATE"
    assert hourly["breakout_origin"]["source_timeframe"] == "1h"
    assert hourly["retest_demand"]["source_timeframe"] == "1h"
    assert hourly["deep_htf_demand"]["source_timeframe"] == "1d"
    assert hourly["nearest_htf_supply"]["source_timeframe"] == "1d"
    assert hourly["nearest_htf_supply"]["first_reaction_level"] == 105.0
    assert hourly["nearest_htf_supply"]["invalidation_level"] > 110.0
    assert hourly["supply_sr_confluence"] is True


def test_breakout_phase_requires_acceptance_before_retest():
    frame = _frame([98, 100, 103, 104, 103.2])
    zone = {"lower": 102.5, "upper": 103.0}

    pending = _breakout_phase(
        frame.iloc[:3],
        breakout_zone=zone,
        breakout_level=103.5,
        trade_readiness="WATCH_ONLY",
    )
    accepted = _breakout_phase(
        frame.iloc[:4],
        breakout_zone=zone,
        breakout_level=103.5,
        trade_readiness="WATCH_ONLY",
    )
    retested = _breakout_phase(
        frame,
        breakout_zone=zone,
        breakout_level=103.5,
        trade_readiness="WATCH_ONLY",
    )

    assert pending["state"] == "CANDIDATE"
    assert accepted["state"] == "ACCEPTED"
    assert retested["state"] == "RETEST_HELD"
    assert retested["accepted_at"] is not None
    assert retested["retested_at"] is not None


def test_distant_htf_demand_is_deep_support_not_retest_entry():
    frames = {"15m": _frame([99.0] * 30 + [100.0]), "1d": _frame([90.0] * 30 + [100.0])}
    timeframes = {
        "15m": {
            "order_blocks": {"bullish_obs": [], "bearish_obs": []},
            "indicators": {"ema": {"20": 99}},
        },
        "1d": {
            "order_blocks": {
                "bullish_obs": [_order_block(direction="bullish", timeframe="1d", low=40, high=50)],
                "bearish_obs": [],
            },
            "indicators": {"ema": {"20": 90}},
        },
    }
    professional_levels = {
        "price_plan": {"market_mode": "TREND"},
        "timeframe_trade_map": {
            "15m": {
                "trade_readiness": "WATCH_ONLY",
                "bullish_above": 105,
                "resistance_zone": {"lower": 103, "upper": 104},
            }
        },
    }

    report = build_market_playbook(frames, timeframes, professional_levels)["order_block_map"]["15m"]

    assert report["retest_demand"] is None
    assert report["deep_htf_demand"]["source_timeframe"] == "1d"
    assert report["deep_htf_demand"]["distance_atr"] > 3
    assert report["recommended_route"] == "WAIT_FOR_STRUCTURE"


def _pullback_fixture(*, market_mode: str = "TREND", sweep: dict | None = None) -> tuple[dict, dict, dict]:
    hourly = _frame([100.0] * 30)
    hourly.loc[29, "close"] = 102.0
    frames = {"1h": hourly}
    timeframes = {
        "1m": {
            "market_structure": {"status": "transitional"},
            "price_location": {"status": "MID_RANGE"},
            "indicators": {"price": 102.0, "ema": {"20": 99.0, "50": 98.0, "state": "MIXED"}},
        },
        "1w": {
            "market_structure": {"status": "bullish"},
            "price_location": {"status": "AT_SUPPORT"},
            "indicators": {"price": 102.0, "ema": {"20": 100.0, "50": 95.0, "state": "BULLISH_STACK"}},
        },
        "1d": {
            "market_structure": {"status": "bullish"},
            "price_location": {"status": "AT_SUPPORT"},
            "liquidity_sweeps": {"latest_sweep_low": None},
            "candlestick_patterns": [],
        },
        "1h": {
            "market_structure": {"status": "bullish"},
            "price_location": {"status": "AT_SUPPORT"},
            "liquidity_sweeps": {"latest_sweep_low": sweep},
        },
    }
    levels = {
        "price_plan": {
            "market_mode": market_mode,
            "current_price": 102.0,
            "execution_resistance_zone": {"lower": 112.0, "upper": 113.0},
            "major_resistance_zone": {"lower": 120.0, "upper": 122.0},
        },
        "timeframe_trade_map": {
            "1w": {
                "buying_zone": {
                    "center": 100.0,
                    "lower": 99.0,
                    "upper": 101.0,
                    "atr_buffer": 2.0,
                    "quality_score": 78,
                    "quality_grade": "STRONG",
                    "lifecycle": "FRESH",
                    "distance_pct": 0.5,
                },
                "invalid_below": 96.0,
                "resistance_zone": {"lower": 118.0, "upper": 120.0},
            },
            "1d": {"resistance_zone": {"lower": 115.0, "upper": 116.0}},
            "1h": {
                "relative_volume": 1.4,
                "resistance_zone": {"lower": 112.0, "upper": 113.0},
            },
        },
    }
    return frames, timeframes, levels


def test_pullback_model_releases_only_fresh_hourly_sweep_at_htf_support():
    sweep = {
        "direction": "bullish",
        "side": "low",
        "lifecycle": "ACTIVE",
        "recency_bars": 0,
        "ref_price": 100.0,
        "sweep_at": "2026-08-29T11:15:00+05:30",
        "confirmed_at": "2026-08-29T12:15:00+05:30",
        "sweep_candle": {"open": 100.5, "high": 101.0, "low": 98.5, "close": 100.2},
        "confirmation_candle": {"close": 102.0, "trigger": 101.0},
    }
    frames, timeframes, levels = _pullback_fixture(sweep=sweep)

    result = _build_pullback_model(frames, timeframes, levels)

    assert result["state"] == "ENTRY_READY"
    assert result["fresh_entry_allowed"] is True
    assert result["route"] == "UPTREND_PULLBACK"
    assert result["entry_plan"]["entry_after_1h_close"] == 102.0
    assert result["entry_plan"]["trade_stop"] < 98.5
    assert result["entry_plan"]["targets"][0]["price"] == 112.0
    assert result["entry_plan"]["targets"][0]["risk_reward"] >= 2.0


def test_pullback_model_vetoes_sideways_market_even_with_valid_sweep():
    sweep = {
        "direction": "bullish",
        "side": "low",
        "lifecycle": "ACTIVE",
        "recency_bars": 0,
        "ref_price": 100.0,
        "sweep_candle": {"low": 98.5},
        "confirmation_candle": {"close": 102.0, "trigger": 101.0},
    }
    frames, timeframes, levels = _pullback_fixture(market_mode="RANGE", sweep=sweep)

    result = _build_pullback_model(frames, timeframes, levels)

    assert result["state"] == "AVOID_SIDEWAYS"
    assert result["fresh_entry_allowed"] is False
    assert result["entry_plan"]["state"] == "LOCKED"


def test_pullback_model_does_not_chase_resistance_without_htf_anchor():
    frames, timeframes, levels = _pullback_fixture(sweep=None)
    timeframes["1w"]["price_location"] = {"status": "AT_RESISTANCE"}
    timeframes["1h"]["price_location"] = {"status": "AT_RESISTANCE"}

    result = _build_pullback_model(frames, timeframes, levels)

    assert result["state"] == "NO_FRESH_ENTRY"
    assert result["fresh_entry_allowed"] is False
    assert result["route"] == "UPTREND_PULLBACK"


def test_pullback_daily_trail_rejects_stale_liquidity_sweep():
    frames, timeframes, levels = _pullback_fixture(sweep=None)
    daily_sweep = {
        "direction": "bullish",
        "side": "low",
        "lifecycle": "ACTIVE",
        "recency_bars": 6,
    }
    timeframes["1d"]["liquidity_sweeps"] = {"latest_sweep_low": daily_sweep}

    stale = _build_pullback_model(frames, timeframes, levels)
    daily_sweep["recency_bars"] = 2
    fresh = _build_pullback_model(frames, timeframes, levels)

    assert stale["management_plan"]["state"] == "WAIT_FOR_DAILY_CONFIRMATION"
    assert fresh["management_plan"]["state"] == "TRAIL_ON_DAILY_CLOSE"


def test_pullback_anchor_uses_latest_hourly_close_not_stale_htf_distance():
    frames, timeframes, levels = _pullback_fixture(sweep=None)
    levels["timeframe_trade_map"]["1w"]["buying_zone"].update(
        {"center": 50.0, "lower": 49.0, "upper": 51.0, "distance_pct": 0.2}
    )

    result = _build_pullback_model(frames, timeframes, levels)

    assert result["anchor"] is None
    assert result["state"] == "WAIT_FOR_PULLBACK"
