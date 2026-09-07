"""Regime-aware multi-timeframe support/resistance for JOVADO.

This version keeps historical price zones, structural hierarchy and
volatility projections separate. It only consumes closed candles.
"""

from __future__ import annotations

from collections import defaultdict
from math import log2
from typing import Any

import numpy as np
import pandas as pd

LEVEL_ENGINE_VERSION = "jovado-levels-2.2.0"
ATR_INVALIDATION_MULTIPLIER = 0.15
MIN_RISK_REWARD = 2.0
RELATIVE_VOLUME_CONFIRMATION = 1.2
TIMEFRAME_WEIGHT = {"1m": 5.0, "1w": 4.0, "1d": 3.0, "1h": 2.0, "15m": 1.0}
TIMEFRAME_ORDER = tuple(TIMEFRAME_WEIGHT)
RECENCY_WINDOW = {"1m": 36, "1w": 104, "1d": 252, "1h": 300, "15m": 300}
SWING_WIDTH = 3
OUTCOME_BARS = 5
EXTERNAL_SWING_WIDTH = {"1m": 3, "1w": 3, "1d": 10, "1h": 18, "15m": 24}

# Timeframe-specific windows/tolerances are ported from the legacy TAOS study
# that was checked against the user's hand-marked charts.
ROLLING_WINDOWS = {
    "1m": [2, 3, 4, 6, 9, 12, 18, 24, 36, 48, 60],
    "1w": [2, 3, 4, 5, 7, 10, 15, 20, 25, 30, 40, 50, 75, 100, 130],
    "1d": [5, 10, 15, 20, 30, 40, 50, 75, 100, 150, 200, 250, 300, 400, 600, 750],
    "1h": [5, 10, 15, 20, 30, 40, 50, 75, 100, 150, 200, 250, 300, 400],
    "15m": [5, 10, 15, 20, 25, 30, 40, 50, 75, 100, 125, 150, 175, 200, 300, 400, 600],
}
ROLLING_CLUSTER_TOLERANCE = {"1m": 2.5, "1w": 2.0, "1d": 1.2, "1h": 1.2, "15m": 0.5}
ROLLING_CONFIRMATION_BARS = {"1m": 2, "1w": 2, "1d": 3, "1h": 3, "15m": 3}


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


def _is_external_swing(
    highs: np.ndarray,
    lows: np.ndarray,
    index: int,
    kind: str,
    timeframe: str,
) -> bool:
    width = EXTERNAL_SWING_WIDTH[timeframe]
    if index < width or index >= len(highs) - width:
        return False
    start, end = index - width, index + width + 1
    if kind == "high":
        return bool(highs[index] == np.max(highs[start:end]))
    return bool(lows[index] == np.min(lows[start:end]))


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
                    "external": _is_external_swing(highs, lows, index, kind, timeframe),
                }
            )
    return candidates[-120:]


def _cluster_candidates(
    candidates: list[dict[str, Any]], tolerance_abs: float
) -> list[list[dict[str, Any]]]:
    clusters: list[list[dict[str, Any]]] = []
    for candidate in sorted(candidates, key=lambda item: item["price"]):
        if not clusters:
            clusters.append([candidate])
            continue
        current = clusters[-1]
        center = float(
            np.average(
                [item["price"] for item in current],
                weights=[TIMEFRAME_WEIGHT[item["timeframe"]] for item in current],
            )
        )
        if abs(candidate["price"] - center) <= tolerance_abs:
            current.append(candidate)
        else:
            clusters.append([candidate])
    return clusters


def _reaction(
    candidate: dict[str, Any], frame: pd.DataFrame, lower: float, upper: float
) -> str:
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
    unique_tfs = sorted(
        {item["timeframe"] for item in cluster},
        key=lambda value: -TIMEFRAME_WEIGHT[value],
    )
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
    volume_points = min(
        10.0,
        max(0.0, float(np.mean([item["volume_ratio"] for item in cluster])) - 0.8) * 8.0,
    )

    ob_confluence = False
    for analysis in legacy_timeframes.values():
        order_blocks = analysis.get("order_blocks", {})
        for key in ("bullish_obs", "bearish_obs"):
            if any(
                item.get("low", 0) <= center <= item.get("high", 0)
                for item in order_blocks.get(key, [])
            ):
                ob_confluence = True
                break
        if ob_confluence:
            break
    structure_points = 10.0 if ob_confluence else 0.0
    penalty = min(20.0, reactions["held_break"] * 5.0 + max(0, len(cluster) - 8) * 1.5)
    score = max(
        0.0,
        min(
            100.0,
            timeframe_points
            + touch_points
            + rejection_points
            + recency_points
            + volume_points
            + structure_points
            - penalty,
        ),
    )

    if spot > upper:
        interaction_state, role = "ABOVE", "support"
    elif spot < lower:
        interaction_state, role = "BELOW", "resistance"
    else:
        interaction_state = "TESTING"
        high_count = sum(1 for item in cluster if item["kind"] == "high")
        role = "resistance" if high_count >= len(cluster) - high_count else "support"
    expected_kind = "low" if role == "support" else "high"
    matching = sum(1 for item in cluster if item["kind"] == expected_kind)
    role_flip = len(cluster) - matching > matching
    external_evidence = sum(
        1
        for item in cluster
        if item["external"] and item["timeframe"] in {"1m", "1w", "1d"}
    )
    htf_evidence = sum(1 for item in cluster if item["timeframe"] in {"1m", "1w"})
    structural_score = min(
        100.0,
        timeframe_points
        + rejection_points
        + min(25.0, external_evidence * 8.0)
        + min(20.0, htf_evidence * 4.0)
        + structure_points,
    )
    hierarchy = "MAJOR" if external_evidence > 0 or htf_evidence > 0 else "TACTICAL"
    if interaction_state == "TESTING":
        acceptance_state = "TESTING"
    elif role_flip and role == "support":
        acceptance_state = "ACCEPTED_BREAKOUT"
    elif role_flip:
        acceptance_state = "ACCEPTED_BREAKDOWN"
    else:
        acceptance_state = "ACTIVE"
    distance_pct = 0.0 if lower <= spot <= upper else abs(center - spot) / spot * 100
    priority = score - min(distance_pct, 20.0) * 1.25
    grade = _grade(score)
    return {
        "center": round(center, 2),
        "lower": round(lower, 2),
        "upper": round(upper, 2),
        "role": role,
        "state": "ACTIVE" if grade != "DEVELOPING" else "WATCH",
        "grade": grade,
        "hierarchy": hierarchy,
        "interaction_state": interaction_state,
        "acceptance_state": acceptance_state,
        "strength_score": round(score),
        "structural_score": round(structural_score),
        "priority_score": round(priority, 1),
        "distance_pct": round(distance_pct, 2),
        "timeframes": unique_tfs,
        "touches": len(cluster),
        "strong_rejections": reactions["strong_rejection"],
        "valid_rejections": reactions["valid_rejection"],
        "failed_breaks": reactions["failed_break"],
        "held_breaks": reactions["held_break"],
        "external_swings": external_evidence,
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
    strongest = sorted(pool, key=lambda zone: (-zone["strength_score"], zone["distance_pct"]))[:8]
    nearest = min(pool, key=lambda zone: zone["distance_pct"], default=None)
    tactical = nearest
    major_pool = [zone for zone in pool if zone["hierarchy"] == "MAJOR"]
    distinct_major_pool = [
        zone
        for zone in major_pool
        if tactical is None
        or zone["upper"] < tactical["lower"]
        or zone["lower"] > tactical["upper"]
    ]
    if distinct_major_pool:
        major_pool = distinct_major_pool
    major = min(
        major_pool,
        key=lambda zone: (
            zone["distance_pct"],
            -zone["structural_score"],
            -zone["strength_score"],
        ),
        default=None,
    )
    return {
        "strongest": strongest,
        "nearest": nearest,
        "tactical": tactical,
        "major": major,
        "decision": tactical,
    }


def _rolling_clusters(frame: pd.DataFrame, timeframe: str, spot: float) -> list[dict[str, Any]]:
    raw: list[dict[str, Any]] = []
    for window in ROLLING_WINDOWS[timeframe]:
        if len(frame) < window:
            continue
        sample = frame.tail(window)
        low = float(sample["low"].min())
        high = float(sample["high"].max())
        if low < spot:
            low_position = int(np.flatnonzero(frame["low"].to_numpy(dtype=float) == low)[-1])
            raw.append(
                {
                    "price": low,
                    "role": "support",
                    "window": window,
                    "age_bars": len(frame) - 1 - low_position,
                }
            )
        if high > spot:
            high_position = int(np.flatnonzero(frame["high"].to_numpy(dtype=float) == high)[-1])
            raw.append(
                {
                    "price": high,
                    "role": "resistance",
                    "window": window,
                    "age_bars": len(frame) - 1 - high_position,
                }
            )

    records: list[dict[str, Any]] = []
    for role in ("support", "resistance"):
        ordered = sorted(
            (item for item in raw if item["role"] == role),
            key=lambda item: item["price"],
        )
        groups: list[list[dict[str, Any]]] = []
        for item in ordered:
            if not groups:
                groups.append([item])
                continue
            anchor = groups[-1][0]["price"]
            if abs(item["price"] - anchor) / anchor * 100 <= ROLLING_CLUSTER_TOLERANCE[timeframe]:
                groups[-1].append(item)
            else:
                groups.append([item])
        for group in groups:
            prices = [item["price"] for item in group]
            windows = sorted({item["window"] for item in group})
            lower, upper = min(prices), max(prices)
            center = (lower + upper) / 2
            confirmations = len(windows)
            maximum_window = max(windows)
            age_bars = min(item["age_bars"] for item in group)
            confirmation_state = (
                "CONFIRMED"
                if age_bars >= ROLLING_CONFIRMATION_BARS[timeframe]
                else "DEVELOPING"
            )
            if confirmation_state == "DEVELOPING":
                hierarchy = "DEVELOPING"
            elif timeframe in {"1m", "1w"}:
                hierarchy = "MAJOR"
            elif timeframe == "1d" and (maximum_window >= 75 or confirmations >= 3):
                hierarchy = "MAJOR"
            else:
                hierarchy = "TACTICAL"
            strength = min(
                100,
                round(
                    32
                    + confirmations * 7
                    + min(20, log2(maximum_window) * 3)
                    + TIMEFRAME_WEIGHT[timeframe] * 3
                ),
            )
            records.append(
                {
                    "id": f"{timeframe}-{role}-{round(center, 2)}",
                    "timeframe": timeframe,
                    "center": round(center, 2),
                    "lower": round(lower, 2),
                    "upper": round(upper, 2),
                    "role": role,
                    "hierarchy": hierarchy,
                    "strength_score": strength,
                    "distance_pct": round(abs(center - spot) / spot * 100, 2),
                    "windows": windows,
                    "confirmations": confirmations,
                    "confirmation_state": confirmation_state,
                    "age_bars": age_bars,
                    "source": "MULTI_WINDOW_EXTREME",
                }
            )
    return sorted(records, key=lambda item: item["center"])


def _timeframe_level_map(
    frames: dict[str, pd.DataFrame], spot: float
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for timeframe in TIMEFRAME_ORDER:
        frame = frames.get(timeframe)
        if frame is None or frame.empty:
            result[timeframe] = {
                "status": "unavailable",
                "levels": [],
                "nearest_support": None,
                "nearest_resistance": None,
            }
            continue
        levels = _rolling_clusters(frame, timeframe, spot)
        supports = [level for level in levels if level["role"] == "support"]
        resistances = [level for level in levels if level["role"] == "resistance"]
        result[timeframe] = {
            "status": "ready",
            "levels": levels,
            "nearest_support": min(
                supports, key=lambda item: item["distance_pct"], default=None
            ),
            "nearest_resistance": min(
                resistances, key=lambda item: item["distance_pct"], default=None
            ),
        }
    return _score_timeframe_levels(result, frames, spot)


def _latest_atr(frame: pd.DataFrame, spot: float) -> float:
    atr_values = _atr(frame)
    value = float(atr_values.iloc[-1]) if len(atr_values) and not pd.isna(atr_values.iloc[-1]) else 0.0
    return value if value > 0 else spot * 0.015


def _level_quality(
    level: dict[str, Any],
    frame: pd.DataFrame,
    all_groups: dict[str, dict[str, Any]],
    spot: float,
) -> dict[str, Any]:
    """Score one timeframe level from closed-candle evidence only.

    The seven components deliberately total 100 points.  Quality describes
    the level, not whether a trade is ready; trade readiness is calculated
    separately below.
    """
    atr_now = _latest_atr(frame, spot)
    buffer = atr_now * ATR_INVALIDATION_MULTIPLIER
    lower, upper = float(level["lower"]), float(level["upper"])
    role = str(level["role"])
    confirmed = level["confirmation_state"] == "CONFIRMED"

    if level["hierarchy"] == "MAJOR":
        structure_points = 25.0
    elif confirmed:
        structure_points = min(23.0, 17.0 + float(level["confirmations"]) * 1.5)
    else:
        structure_points = 10.0

    confluence_weights = {"1m": 6.0, "1w": 5.0, "1d": 4.0, "1h": 3.0, "15m": 2.0}
    tolerance = max(spot * 0.0035, atr_now * 0.35)
    matching_timeframes: list[str] = []
    for timeframe, group in all_groups.items():
        if timeframe == level["timeframe"]:
            continue
        if any(
            item["role"] == role and abs(float(item["center"]) - float(level["center"])) <= tolerance
            for item in group.get("levels", [])
        ):
            matching_timeframes.append(timeframe)
    confluence_points = min(20.0, sum(confluence_weights[value] for value in matching_timeframes))

    expanded_lower, expanded_upper = lower - buffer, upper + buffer
    touch_mask = (frame["low"] <= expanded_upper) & (frame["high"] >= expanded_lower)
    touch_indexes = list(frame.index[touch_mask])
    valid_reactions = 0
    strong_reactions = 0
    volume_ratios: list[float] = []
    volume_ma = frame["volume"].rolling(20, min_periods=5).mean()
    for index in touch_indexes:
        candle = frame.loc[index]
        close = float(candle["close"])
        open_price = float(candle["open"])
        if role == "support":
            valid = close >= lower and close >= open_price
            strong = close >= float(level["center"]) + atr_now * 0.35
        else:
            valid = close <= upper and close <= open_price
            strong = close <= float(level["center"]) - atr_now * 0.35
        if valid:
            valid_reactions += 1
        if valid and strong:
            strong_reactions += 1
        base_volume = volume_ma.loc[index]
        if not pd.isna(base_volume) and float(base_volume) > 0 and not pd.isna(candle["volume"]):
            volume_ratios.append(float(candle["volume"]) / float(base_volume))

    reaction_points = min(20.0, strong_reactions * 4.0 + max(0, valid_reactions - strong_reactions) * 2.0)
    mean_volume_ratio = float(np.mean(volume_ratios)) if volume_ratios else 0.0
    volume_points = min(10.0, max(0.0, mean_volume_ratio / 1.5 * 10.0))

    touches = len(touch_indexes)
    if touches <= 1:
        freshness_points = 10.0
    elif touches == 2:
        freshness_points = 8.0
    elif touches == 3:
        freshness_points = 6.0
    else:
        freshness_points = max(0.0, 5.0 - (touches - 4) * 1.25)

    # A rolling extreme does not retain whether it originated as the opposite
    # side, so labelling it a role flip would be guesswork.  Confirmed role
    # flips remain available on the mixed-swing structural zones instead.
    role_flip = False
    history_points = min(8.0, float(level["confirmations"]) * 2.0)
    width = max(upper - lower, spot * 0.0001)
    volatility_points = 5.0 if width <= atr_now else 3.0 if width <= atr_now * 2 else 1.0

    current_close = float(frame["close"].iloc[-1])
    invalidation = lower - buffer if role == "support" else upper + buffer
    broken = current_close < invalidation if role == "support" else current_close > invalidation
    raw_score = (
        structure_points
        + confluence_points
        + reaction_points
        + volume_points
        + freshness_points
        + history_points
        + volatility_points
    )
    score = min(49.0, raw_score) if not confirmed else min(100.0, raw_score)
    if broken:
        score = 0.0
        lifecycle = "BROKEN"
    elif role_flip:
        lifecycle = "ROLE_FLIP"
    elif touches <= 1:
        lifecycle = "FRESH"
    elif touches <= 3:
        lifecycle = "TESTED"
    else:
        lifecycle = "WEAKENING"

    return {
        **level,
        "strength_score": round(score),
        "quality_score": round(score),
        "quality_grade": _grade(score),
        "lifecycle": lifecycle,
        "atr_buffer": round(buffer, 2),
        "invalidation_level": round(invalidation, 2),
        "touches": touches,
        "strong_rejections": strong_reactions,
        "valid_rejections": valid_reactions,
        "role_flip": role_flip,
        "confluent_timeframes": sorted(matching_timeframes, key=lambda value: -TIMEFRAME_WEIGHT[value]),
        "factors": {
            "market_structure": round(structure_points, 1),
            "timeframe_confluence": round(confluence_points, 1),
            "candle_reactions": round(reaction_points, 1),
            "volume_confirmation": round(volume_points, 1),
            "freshness": round(freshness_points, 1),
            "role_flip_history": round(history_points, 1),
            "volatility_context": round(volatility_points, 1),
        },
    }


def _score_timeframe_levels(
    groups: dict[str, dict[str, Any]],
    frames: dict[str, pd.DataFrame],
    spot: float,
) -> dict[str, dict[str, Any]]:
    scored: dict[str, dict[str, Any]] = {}
    for timeframe, group in groups.items():
        frame = frames.get(timeframe)
        if frame is None or frame.empty:
            scored[timeframe] = group
            continue
        levels = [_level_quality(level, frame, groups, spot) for level in group["levels"]]
        supports = [level for level in levels if level["role"] == "support" and level["lifecycle"] != "BROKEN"]
        resistances = [level for level in levels if level["role"] == "resistance" and level["lifecycle"] != "BROKEN"]
        scored[timeframe] = {
            **group,
            "levels": levels,
            "nearest_support": min(supports, key=lambda item: item["distance_pct"], default=None),
            "nearest_resistance": min(resistances, key=lambda item: item["distance_pct"], default=None),
        }
    return scored


def _timeframe_trade_plan(
    frames: dict[str, pd.DataFrame],
    timeframe_levels: dict[str, dict[str, Any]],
    legacy_timeframes: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    plans: dict[str, dict[str, Any]] = {}
    for timeframe in TIMEFRAME_ORDER:
        frame = frames.get(timeframe)
        group = timeframe_levels.get(timeframe, {})
        support = group.get("nearest_support")
        resistance = group.get("nearest_resistance")
        if frame is None or frame.empty:
            plans[timeframe] = {
                "timeframe": timeframe,
                "status": "unavailable",
                "trade_readiness": "UNAVAILABLE",
                "action_text": "Closed-candle data is unavailable for this timeframe.",
                "buying_zone": None,
                "resistance_zone": None,
            }
            continue

        current_price = float(frame["close"].iloc[-1])
        atr_now = _latest_atr(frame, current_price)
        buffer = atr_now * ATR_INVALIDATION_MULTIPLIER
        invalid_below = round(float(support["lower"]) - buffer, 2) if support else None
        bullish_above = round(float(resistance["upper"]) + buffer, 2) if resistance else None
        entry_reference = float(support["upper"]) if support else None
        target_reference = float(resistance["lower"]) if resistance else None
        risk_reward = None
        if entry_reference is not None and invalid_below is not None and target_reference is not None:
            risk = entry_reference - invalid_below
            reward = target_reference - entry_reference
            if risk > 0 and reward > 0:
                risk_reward = round(reward / risk, 2)

        analysis = legacy_timeframes.get(timeframe, {})
        patterns = analysis.get("candlestick_patterns", [])
        bullish_pattern = next(
            (
                pattern
                for pattern in reversed(patterns)
                if pattern.get("context_validated") and pattern.get("direction") == "BULLISH"
            ),
            None,
        )
        relative_volume = analysis.get("indicators", {}).get("relative_volume")
        volume_confirmed = relative_volume is not None and float(relative_volume) >= RELATIVE_VOLUME_CONFIRMATION
        structure_state = str(analysis.get("market_structure", {}).get("status", "UNKNOWN")).upper()
        trend_aligned = any(token in structure_state for token in ("BULL", "UPTREND", "BREAKOUT"))
        near_support = bool(
            support
            and invalid_below is not None
            and invalid_below <= current_price <= float(support["upper"]) + buffer
        )
        breakout_candidate = bool(bullish_above is not None and current_price > bullish_above)
        breakout_retest = bool(
            breakout_candidate
            and bullish_above is not None
            and float(frame["low"].iloc[-1]) <= bullish_above + buffer
            and current_price > bullish_above
        )
        rr_passed = risk_reward is not None and risk_reward >= MIN_RISK_REWARD
        local_trigger = (near_support and bullish_pattern is not None) or breakout_retest

        if not support or not resistance:
            readiness = "NOT_RECOMMENDED"
            trigger_state = "LEVELS_INCOMPLETE"
            action_text = "No trade: this timeframe does not yet have both valid buying and resistance zones."
        elif local_trigger and volume_confirmed and trend_aligned and (rr_passed or breakout_retest):
            readiness = "RECOMMENDED"
            trigger_state = "CONFIRMED"
            action_text = "Local setup confirmed. Use the main Action Board only if its remaining portfolio and supplemental gates also pass."
        elif near_support:
            readiness = "WATCH_ONLY"
            trigger_state = "WAITING_FOR_REJECTION"
            action_text = "Price is at the buying zone. Wait for a bullish closed-candle rejection, volume confirmation and acceptable risk:reward."
        elif breakout_candidate:
            readiness = "WATCH_ONLY"
            trigger_state = "RETEST_PENDING"
            action_text = "Breakout candidate only. Wait for the level to hold on retest with confirmed volume before entry."
        elif risk_reward is not None and not rr_passed:
            readiness = "NOT_RECOMMENDED"
            trigger_state = "INSUFFICIENT_REWARD"
            action_text = "No trade: the next resistance leaves less than 1:2 risk:reward from the buying zone."
        else:
            readiness = "NOT_RECOMMENDED"
            trigger_state = "BETWEEN_LEVELS"
            action_text = "No entry now. Wait for price to reach the buying zone or close above resistance and complete a valid retest."

        entry_state = "READY" if readiness == "RECOMMENDED" else "LOCKED"
        latest_closed_at = frame["date"].iloc[-1] if "date" in frame else None
        plans[timeframe] = {
            "timeframe": timeframe,
            "status": "ready",
            "current_price": round(current_price, 2),
            "latest_closed_at": latest_closed_at,
            "buying_zone": support,
            "resistance_zone": resistance,
            "invalid_below": invalid_below,
            "bullish_above": bullish_above,
            "atr_buffer": round(buffer, 2),
            "trade_readiness": readiness,
            "trigger_state": trigger_state,
            "trigger_detail": (
                f"{bullish_pattern['pattern'].replace('_', ' ')} confirmed"
                if bullish_pattern
                else "Closed-candle trigger pending"
            ),
            "volume_confirmed": volume_confirmed,
            "relative_volume": round(float(relative_volume), 2) if relative_volume is not None else None,
            "trend_aligned": trend_aligned,
            "risk_reward": risk_reward,
            "risk_reward_passed": rr_passed,
            "entry_state": entry_state,
            "entry_reference": round(entry_reference, 2) if entry_state == "READY" and entry_reference is not None else None,
            "stop_reference": invalid_below if entry_state == "READY" else None,
            "target_reference": round(target_reference, 2) if entry_state == "READY" and target_reference is not None else None,
            "action_text": action_text,
        }
    return plans


def _execution_zone_from_level(
    level: dict[str, Any],
    spot: float,
    half_band: float,
) -> dict[str, Any]:
    """Convert a near timeframe reference into a small execution zone."""
    center = float(level["center"])
    band = max(
        spot * 0.0008,
        half_band * 0.35,
        (float(level["upper"]) - float(level["lower"])) / 2,
    )
    confirmed = level["confirmation_state"] == "CONFIRMED"
    score = int(level["strength_score"])
    distance_pct = abs(center - spot) / spot * 100
    return {
        "center": round(center, 2),
        "lower": round(min(float(level["lower"]), center - band), 2),
        "upper": round(max(float(level["upper"]), center + band), 2),
        "role": level["role"],
        "state": "ACTIVE" if confirmed else "WATCH",
        "grade": _grade(score) if confirmed else "DEVELOPING",
        "hierarchy": "TACTICAL",
        "interaction_state": "ABOVE" if center < spot else "BELOW",
        "acceptance_state": "ACTIVE",
        "strength_score": score,
        "structural_score": 0,
        "priority_score": round(score - min(distance_pct, 20.0) * 1.25, 1),
        "distance_pct": round(distance_pct, 2),
        "timeframes": [level["timeframe"]],
        "touches": int(level["confirmations"]),
        "strong_rejections": 0,
        "valid_rejections": 0,
        "failed_breaks": 0,
        "held_breaks": 0,
        "external_swings": 0,
        "role_flip": False,
        "order_block_confluence": False,
        "latest_touch_bars": int(level["age_bars"]),
        "confirmation_state": level["confirmation_state"],
        "source": "TIMEFRAME_EXECUTION",
        "factors": {
            "timeframe_confluence": TIMEFRAME_WEIGHT[level["timeframe"]],
            "touch_quality": float(level["confirmations"]),
            "rejection_quality": 0.0,
            "recency": max(0.0, 10.0 - float(level["age_bars"])),
            "volume_response": 0.0,
            "structure_confluence": 0.0,
            "break_penalty": 0.0,
        },
    }


def _execution_pair(
    timeframe_levels: dict[str, dict[str, Any]],
    structural_side: dict[str, Any],
    role: str,
    spot: float,
    half_band: float,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Pick the nearest decision level plus one distinct backup reference."""
    candidates: list[dict[str, Any]] = []
    nearest_key = f"nearest_{role}"
    for timeframe in ("15m", "1h", "1d"):
        level = timeframe_levels.get(timeframe, {}).get(nearest_key)
        if level:
            candidates.append(_execution_zone_from_level(level, spot, half_band))

    for key in ("tactical", "major"):
        zone = structural_side.get(key)
        if zone:
            structural = dict(zone)
            structural["source"] = "STRUCTURAL_CLUSTER"
            structural["confirmation_state"] = (
                "CONFIRMED" if structural["state"] == "ACTIVE" else "DEVELOPING"
            )
            candidates.append(structural)

    candidates.sort(key=lambda item: item["distance_pct"])
    deduplicated: list[dict[str, Any]] = []
    merge_tolerance = max(spot * 0.0035, half_band * 0.5)
    for candidate in candidates:
        matching_index = next(
            (
                index
                for index, existing in enumerate(deduplicated)
                if abs(existing["center"] - candidate["center"]) <= merge_tolerance
            ),
            None,
        )
        if matching_index is None:
            deduplicated.append(candidate)
            continue
        existing = deduplicated[matching_index]
        candidate_rank = (
            candidate["state"] == "ACTIVE",
            candidate.get("source") == "STRUCTURAL_CLUSTER",
            len(candidate["timeframes"]),
            candidate["strength_score"],
        )
        existing_rank = (
            existing["state"] == "ACTIVE",
            existing.get("source") == "STRUCTURAL_CLUSTER",
            len(existing["timeframes"]),
            existing["strength_score"],
        )
        if candidate_rank > existing_rank:
            deduplicated[matching_index] = candidate

    deduplicated.sort(key=lambda item: item["distance_pct"])
    return (
        deduplicated[0] if deduplicated else None,
        deduplicated[1] if len(deduplicated) > 1 else None,
    )


def _market_mode(
    daily: pd.DataFrame,
    spot: float,
    daily_atr: float,
    resistance: dict[str, Any],
) -> tuple[str, str]:
    prior_high = float(daily["high"].iloc[:-1].max()) if len(daily) > 1 else spot
    if spot >= prior_high - daily_atr * 0.15 and resistance["major"] is None:
        return (
            "PRICE_DISCOVERY",
            "Price is at/above the prior daily ceiling and no confirmed major historical resistance remains overhead.",
        )

    close = daily["close"]
    ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
    ema50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1]) if len(close) >= 50 else ema20
    prior_55_high = float(daily["high"].iloc[-56:-1].max()) if len(daily) >= 56 else prior_high
    if spot > prior_55_high and spot > ema20 > ema50:
        return (
            "BREAKOUT",
            "Daily close is above the prior 55-session ceiling with bullish EMA alignment.",
        )
    if abs(ema20 - ema50) >= daily_atr * 0.45:
        direction = "bullish" if ema20 > ema50 else "bearish"
        return "TREND", f"Daily EMA 20/50 separation shows an established {direction} trend."
    return (
        "RANGE",
        "Daily EMA separation is contained; nearby two-sided levels remain the primary map.",
    )


def _projection_targets(spot: float, daily_atr: float, mode: str) -> list[dict[str, Any]]:
    if mode not in {"PRICE_DISCOVERY", "BREAKOUT"}:
        return []
    return [
        {
            "price": round(spot + daily_atr * multiple, 2),
            "atr_multiple": multiple,
            "kind": "VOLATILITY_PROJECTION",
            "is_resistance": False,
        }
        for multiple in (1.0, 2.0, 3.0)
    ]


def build_level_map(
    frames: dict[str, pd.DataFrame],
    legacy_timeframes: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    daily = frames.get("1d")
    if daily is None or daily.empty:
        return {
            "status": "unavailable",
            "engine_version": LEVEL_ENGINE_VERSION,
            "reason": "daily_series_unavailable",
        }
    spot = float(daily["close"].iloc[-1])
    daily_atr = float(_atr(daily).iloc[-1])
    if not daily_atr or np.isnan(daily_atr):
        daily_atr = spot * 0.015
    cluster_pct = max(0.35, min(1.2, daily_atr / spot * 100 * 0.35))
    tolerance_abs = spot * cluster_pct / 100
    half_band = max(spot * 0.0015, daily_atr * 0.12)

    candidates = [
        candidate
        for timeframe, frame in frames.items()
        for candidate in _confirmed_swings(frame, timeframe)
    ]
    clusters = _cluster_candidates(candidates, tolerance_abs)
    zones = [
        _zone_record(cluster, frames, spot, half_band, legacy_timeframes)
        for cluster in clusters
        if len(cluster) >= 2
    ]
    support = _select(zones, "support")
    resistance = _select(zones, "resistance")
    timeframe_levels = _timeframe_level_map(frames, spot)
    timeframe_trade_map = _timeframe_trade_plan(frames, timeframe_levels, legacy_timeframes)
    execution_support, backup_support = _execution_pair(
        timeframe_levels, support, "support", spot, half_band
    )
    execution_resistance, backup_resistance = _execution_pair(
        timeframe_levels, resistance, "resistance", spot, half_band
    )
    current_test = max(
        (zone for zone in zones if zone["lower"] <= spot <= zone["upper"]),
        key=lambda zone: (zone["structural_score"], zone["strength_score"]),
        default=None,
    )
    tactical_support, tactical_resistance = support["tactical"], resistance["tactical"]
    mode, mode_reason = _market_mode(daily, spot, daily_atr, resistance)
    projections = _projection_targets(spot, daily_atr, mode)
    plan = {
        "status": "MAPPED" if execution_support and (execution_resistance or projections) else "PARTIAL",
        "current_price": round(spot, 2),
        "location": "IN_TEST_ZONE" if current_test else "BETWEEN_LEVELS",
        "market_mode": mode,
        "market_mode_reason": mode_reason,
        "current_test_zone": current_test,
        "support_zone": tactical_support,
        "resistance_zone": tactical_resistance,
        "execution_support_zone": execution_support,
        "execution_resistance_zone": execution_resistance,
        "backup_support_zone": backup_support,
        "backup_resistance_zone": backup_resistance,
        "major_support_zone": support["major"],
        "major_resistance_zone": resistance["major"],
        "bullish_invalidation": (
            round(execution_support["lower"] - daily_atr * 0.12, 2)
            if execution_support
            else None
        ),
        "breakout_acceptance": (
            round(execution_resistance["upper"] + daily_atr * 0.15, 2)
            if execution_resistance
            else None
        ),
        "projection_targets": projections,
        "guidance": [
            "Execution is the nearest 15m/1h/daily or structural reaction area; backup is the next distinct reference.",
            "Major is a separately qualified monthly, weekly, or external-daily structure and is not automatically an entry level.",
            "A level under active test needs a closed-candle reaction or acceptance before it becomes actionable.",
            "When no historical major resistance exists, volatility projections are planning references and are never labelled resistance.",
        ],
    }
    return {
        "status": "ready",
        "engine_version": LEVEL_ENGINE_VERSION,
        "method": "confirmed_swings+external_structure+multi_window_timeframe_ladders",
        "closed_candles_only": True,
        "cluster_tolerance_pct": round(cluster_pct, 3),
        "support": support,
        "resistance": resistance,
        "timeframe_levels": timeframe_levels,
        "timeframe_trade_map": timeframe_trade_map,
        "price_plan": plan,
    }
