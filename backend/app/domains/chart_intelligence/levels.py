"""JOVADO-native multi-timeframe price-level ranking.

This is intentionally separate from the copied Quantora compatibility
engine.  It only consumes closed candles and produces auditable physical
price zones, strength factors, current role, and planning ranges.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np
import pandas as pd

LEVEL_ENGINE_VERSION = "jovado-levels-1.0.0"

TIMEFRAME_WEIGHT = {"1m": 5.0, "1w": 4.0, "1d": 3.0, "1h": 2.0, "15m": 1.0}
RECENCY_WINDOW = {"1m": 36, "1w": 104, "1d": 252, "1h": 300, "15m": 300}
SWING_WIDTH = 3
OUTCOME_BARS = 5


def _atr(frame: pd.DataFrame, period: int = 14) -> pd.Series:
    previous = frame["close"].shift(1)
    true_range = pd.concat(
        [
            frame["high"] - frame["low"],
            (frame["high"] - previous).abs(),
            (frame["low"] - previous).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return true_range.rolling(period).mean()


def _confirmed_swings(frame: pd.DataFrame, timeframe: str) -> list[dict[str, Any]]:
    if len(frame) < SWING_WIDTH * 2 + 1:
        return []
    highs = frame["high"].to_numpy(dtype=float)
    lows = frame["low"].to_numpy(dtype=float)
    volumes = frame["volume"].fillna(0).to_numpy(dtype=float)
    atr_values = _atr(frame).to_numpy(dtype=float)
    candidates: list[dict[str, Any]] = []
    for index in range(SWING_WIDTH, len(frame) - SWING_WIDTH):
        start, end = index - SWING_WIDTH, index + SWING_WIDTH + 1
        kinds: list[tuple[str, float]] = []
        if highs[index] == np.max(highs[start:end]):
            kinds.append(("high", highs[index]))
        if lows[index] == np.min(lows[start:end]):
            kinds.append(("low", lows[index]))
        if not kinds:
            continue
        volume_base = float(np.mean(volumes[max(0, index - 20) : index]))
        volume_ratio = float(volumes[index] / volume_base) if volume_base > 0 else 1.0
        atr_value = float(atr_values[index]) if not np.isnan(atr_values[index]) else 0.0
        for kind, price in kinds:
            candidates.append(
                {
                    "timeframe": timeframe,
                    "kind": kind,
                    "price": float(price),
                    "index": index,
                    "recency_bars": len(frame) - 1 - index,
                    "atr": atr_value,
                    "volume_ratio": volume_ratio,
                }
            )
    # A bounded recent history keeps ancient levels from dominating solely
    # because a provider returned more candles for one timeframe.
    return candidates[-120:]


def _cluster_candidates(candidates: list[dict[str, Any]], tolerance_abs: float) -> list[list[dict[str, Any]]]:
    clusters: list[list[dict[str, Any]]] = []
    for candidate in sorted(candidates, key=lambda item: item["price"]):
        if not clusters:
            clusters.append([candidate])
            continue
        current = clusters[-1]
        center = float(np.average([item["price"] for item in current], weights=[TIMEFRAME_WEIGHT[item["timeframe"]] for item in current]))
        if abs(candidate["price"] - center) <= tolerance_abs:
            current.append(candidate)
        else:
            clusters.append([candidate])
    return clusters


def _reaction(candidate: dict[str, Any], frame: pd.DataFrame, lower: float, upper: float) -> str:
    start = candidate["index"] + SWING_WIDTH + 1
    outcome = frame.iloc[start : start + OUTCOME_BARS]
    if len(outcome) < OUTCOME_BARS:
        return "unconfirmed"
    closes = outcome["close"].to_numpy(dtype=float)
    atr_value = candidate["atr"]
    if atr_value <= 0:
        return "unconfirmed"
    if candidate["kind"] == "low":
        crossed = bool(np.any(closes < lower))
        if crossed:
            return "held_break" if closes[-1] < lower else "failed_break"
        move = (float(np.max(closes)) - candidate["price"]) / atr_value
    else:
        crossed = bool(np.any(closes > upper))
        if crossed:
            return "held_break" if closes[-1] > upper else "failed_break"
        move = (candidate["price"] - float(np.min(closes))) / atr_value
    if move >= 1.5:
        return "strong_rejection"
    if move >= 0.75:
        return "valid_rejection"
    return "weak_reaction"


def _grade(score: float) -> str:
    if score >= 80:
        return "VERY_STRONG"
    if score >= 65:
        return "STRONG"
    if score >= 50:
        return "VALID"
    return "DEVELOPING"


def _zone_record(
    cluster: list[dict[str, Any]],
    frames: dict[str, pd.DataFrame],
    spot: float,
    half_band: float,
    legacy_timeframes: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    weights = [TIMEFRAME_WEIGHT[item["timeframe"]] for item in cluster]
    center = float(np.average([item["price"] for item in cluster], weights=weights))
    dispersion = float(np.std([item["price"] for item in cluster])) if len(cluster) > 1 else 0.0
    band = max(half_band, min(dispersion * 1.25, half_band * 2.0))
    lower, upper = center - band, center + band
    unique_tfs = sorted({item["timeframe"] for item in cluster}, key=lambda value: -TIMEFRAME_WEIGHT[value])
    reactions = defaultdict(int)
    for candidate in cluster:
        reactions[_reaction(candidate, frames[candidate["timeframe"]], lower, upper)] += 1

    timeframe_points = min(30.0, sum(TIMEFRAME_WEIGHT[value] * 2 for value in unique_tfs))
    touch_points = min(20.0, len(cluster) * 2.5)
    rejection_points = min(
        20.0,
        reactions["strong_rejection"] * 5.0
        + reactions["valid_rejection"] * 3.0
        + reactions["failed_break"] * 2.0,
    )
    recency_values = [
        max(0.0, 1.0 - item["recency_bars"] / RECENCY_WINDOW[item["timeframe"]])
        for item in cluster
    ]
    recency_points = 10.0 * float(np.average(recency_values, weights=weights))
    volume_points = min(10.0, max(0.0, float(np.mean([item["volume_ratio"] for item in cluster])) - 0.8) * 8.0)

    ob_confluence = False
    for timeframe, analysis in legacy_timeframes.items():
        order_blocks = analysis.get("order_blocks", {})
        for key in ("bullish_obs", "bearish_obs"):
            if any(item.get("low", 0) <= center <= item.get("high", 0) for item in order_blocks.get(key, [])):
                ob_confluence = True
                break
        if ob_confluence:
            break
    structure_points = 10.0 if ob_confluence else 0.0
    penalty = min(20.0, reactions["held_break"] * 5.0 + max(0, len(cluster) - 8) * 1.5)
    score = max(0.0, min(100.0, timeframe_points + touch_points + rejection_points + recency_points + volume_points + structure_points - penalty))

    role = "support" if center < spot else "resistance"
    expected_kind = "low" if role == "support" else "high"
    matching = sum(1 for item in cluster if item["kind"] == expected_kind)
    opposite = len(cluster) - matching
    role_flip = opposite > matching
    distance_pct = abs(center - spot) / spot * 100
    priority = score - min(distance_pct, 20.0) * 1.25
    grade = _grade(score)
    state = "ACTIVE" if grade != "DEVELOPING" else "WATCH"
    return {
        "center": round(center, 2),
        "lower": round(lower, 2),
        "upper": round(upper, 2),
        "role": role,
        "state": state,
        "grade": grade,
        "strength_score": round(score),
        "priority_score": round(priority, 1),
        "distance_pct": round(distance_pct, 2),
        "timeframes": unique_tfs,
        "touches": len(cluster),
        "strong_rejections": reactions["strong_rejection"],
        "valid_rejections": reactions["valid_rejection"],
        "failed_breaks": reactions["failed_break"],
        "held_breaks": reactions["held_break"],
        "role_flip": role_flip,
        "order_block_confluence": ob_confluence,
        "latest_touch_bars": min(item["recency_bars"] for item in cluster),
        "factors": {
            "timeframe_confluence": round(timeframe_points, 1),
            "touch_quality": round(touch_points, 1),
            "rejection_quality": round(rejection_points, 1),
            "recency": round(recency_points, 1),
            "volume_response": round(volume_points, 1),
            "structure_confluence": round(structure_points, 1),
            "break_penalty": round(penalty, 1),
        },
    }


def _select(zones: list[dict[str, Any]], role: str) -> dict[str, Any]:
    active = [zone for zone in zones if zone["role"] == role and zone["state"] == "ACTIVE"]
    pool = active or [zone for zone in zones if zone["role"] == role]
    strongest = sorted(pool, key=lambda zone: (-zone["strength_score"], zone["distance_pct"]))[:5]
    nearest = min(pool, key=lambda zone: zone["distance_pct"], default=None)
    practical = [zone for zone in pool if zone["distance_pct"] <= 10.0]
    decision = max(practical or pool, key=lambda zone: zone["priority_score"], default=None)
    return {"strongest": strongest, "nearest": nearest, "decision": decision}


def build_level_map(
    frames: dict[str, pd.DataFrame],
    legacy_timeframes: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    daily = frames.get("1d")
    if daily is None or daily.empty:
        return {"status": "unavailable", "engine_version": LEVEL_ENGINE_VERSION, "reason": "daily_series_unavailable"}
    spot = float(daily["close"].iloc[-1])
    daily_atr = float(_atr(daily).iloc[-1])
    if not daily_atr or np.isnan(daily_atr):
        daily_atr = spot * 0.015
    cluster_pct = max(0.35, min(1.2, daily_atr / spot * 100 * 0.35))
    tolerance_abs = spot * cluster_pct / 100
    half_band = max(spot * 0.0015, daily_atr * 0.12)

    candidates = [candidate for timeframe, frame in frames.items() for candidate in _confirmed_swings(frame, timeframe)]
    clusters = _cluster_candidates(candidates, tolerance_abs)
    zones = [
        _zone_record(cluster, frames, spot, half_band, legacy_timeframes)
        for cluster in clusters
        if len(cluster) >= 2
    ]
    support = _select(zones, "support")
    resistance = _select(zones, "resistance")
    decision_support, decision_resistance = support["decision"], resistance["decision"]
    location = "BETWEEN_LEVELS"
    if decision_support and decision_support["lower"] <= spot <= decision_support["upper"]:
        location = "IN_SUPPORT_ZONE"
    elif decision_resistance and decision_resistance["lower"] <= spot <= decision_resistance["upper"]:
        location = "IN_RESISTANCE_ZONE"

    buffer = daily_atr * 0.25
    plan = {
        "status": "MAPPED" if decision_support and decision_resistance else "PARTIAL",
        "current_price": round(spot, 2),
        "location": location,
        "support_zone": decision_support,
        "resistance_zone": decision_resistance,
        "bullish_invalidation": round(decision_support["lower"] - buffer, 2) if decision_support else None,
        "breakout_acceptance": round(decision_resistance["upper"] + daily_atr * 0.15, 2) if decision_resistance else None,
        "guidance": [
            "Support is a reaction area, not an automatic buy: require a bullish closed-candle response.",
            "Resistance is a supply/trim area: require rejection or acceptance above it before acting.",
            "A close through invalidation retires the current bullish plan; a close above breakout acceptance changes the map.",
        ],
    }
    return {
        "status": "ready",
        "engine_version": LEVEL_ENGINE_VERSION,
        "method": "confirmed_fractal_swings+centroid_clustering+multi_timeframe_weighting",
        "closed_candles_only": True,
        "cluster_tolerance_pct": round(cluster_pct, 3),
        "support": support,
        "resistance": resistance,
        "price_plan": plan,
    }
