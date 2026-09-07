"""Closed-candle market phase, liquidity-event and order-block planning helpers."""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.engines.research import trend_analyzer as legacy_trend


TIMEFRAME_ORDER = ("1m", "1w", "1d", "1h", "15m")
TIMEFRAME_WEIGHT = {"1m": 5, "1w": 4, "1d": 3, "1h": 2, "15m": 1}
HIGHER_TIMEFRAMES = {
    "1m": ("1m",),
    "1w": ("1m",),
    "1d": ("1m", "1w"),
    "1h": ("1m", "1w", "1d"),
    "15m": ("1m", "1w", "1d", "1h"),
}
ATR_BUFFER_MULTIPLIER = 0.15
CONTINUATION_MAX_DISTANCE_ATR = 3.0
PULLBACK_SWEEP_MAX_RECENCY_BARS = 3
PULLBACK_DAILY_SWEEP_MAX_RECENCY_BARS = 5
PULLBACK_MIN_RELATIVE_VOLUME = 1.0
PULLBACK_MIN_RISK_REWARD = 2.0
SUPPORT_LOCATIONS = {"AT_SUPPORT", "NEAR_SUPPORT"}
RESISTANCE_LOCATIONS = {"AT_RESISTANCE", "NEAR_RESISTANCE"}


def _latest_atr(frame: pd.DataFrame, spot: float) -> float:
    if frame.empty:
        return max(spot * 0.01, 0.01)
    atr = legacy_trend._atr(frame, 14)
    value = atr.iloc[-1] if len(atr) else None
    if value is None or pd.isna(value) or float(value) <= 0:
        return max(spot * 0.01, 0.01)
    return float(value)


def _distance_to_zone(spot: float, low: float, high: float) -> float:
    if low <= spot <= high:
        return 0.0
    return min(abs(spot - low), abs(spot - high)) / spot * 100 if spot else 0.0


def _absolute_distance_to_zone(spot: float, low: float, high: float) -> float:
    if low <= spot <= high:
        return 0.0
    return min(abs(spot - low), abs(spot - high))


def _overlaps(left: dict[str, Any] | None, right: dict[str, Any] | None) -> bool:
    if not left or not right:
        return False
    return float(left["low"]) <= float(right["upper"]) and float(left["high"]) >= float(right["lower"])


def _decorate_order_block(
    order_block: dict[str, Any],
    *,
    source_timeframe: str,
    spot: float,
    frame: pd.DataFrame,
    source_kind: str,
) -> dict[str, Any]:
    low = float(order_block["low"])
    high = float(order_block["high"])
    midpoint = float(order_block["midpoint"])
    buffer = _latest_atr(frame, spot) * ATR_BUFFER_MULTIPLIER
    bullish = order_block.get("direction") == "bullish"
    return {
        **order_block,
        "source_timeframe": source_timeframe,
        "source_kind": source_kind,
        "distance_pct": round(_distance_to_zone(spot, low, high), 2),
        "first_reaction_level": round(high if bullish else low, 2),
        "decision_level": round(midpoint, 2),
        "invalidation_level": round(low - buffer if bullish else high + buffer, 2),
        "atr_buffer": round(buffer, 2),
    }


def _available_order_blocks(
    timeframes: dict[str, dict[str, Any]],
    frames: dict[str, pd.DataFrame],
    *,
    candidate_timeframes: tuple[str, ...],
    side: str,
    spot: float,
    selected_timeframe: str,
) -> list[dict[str, Any]]:
    key = "bullish_obs" if side == "demand" else "bearish_obs"
    candidates: list[dict[str, Any]] = []
    for timeframe in candidate_timeframes:
        frame = frames.get(timeframe)
        if frame is None or frame.empty:
            continue
        for order_block in timeframes.get(timeframe, {}).get("order_blocks", {}).get(key, []):
            if order_block.get("lifecycle") == "INVALIDATED":
                continue
            low, high = float(order_block["low"]), float(order_block["high"])
            if side == "demand" and low > spot:
                continue
            if side == "supply" and high < spot:
                continue
            candidates.append(
                _decorate_order_block(
                    order_block,
                    source_timeframe=timeframe,
                    spot=spot,
                    frame=frame,
                    source_kind="HIGHER_TIMEFRAME" if timeframe != selected_timeframe else "SAME_TIMEFRAME",
                )
            )
    return sorted(
        candidates,
        key=lambda item: (item["distance_pct"], -TIMEFRAME_WEIGHT[item["source_timeframe"]]),
    )


def _with_execution_distance(
    candidates: list[dict[str, Any]],
    *,
    selected_frame: pd.DataFrame,
    spot: float,
) -> list[dict[str, Any]]:
    selected_atr = _latest_atr(selected_frame, spot)
    return [
        {
            **candidate,
            "distance_atr": round(
                _absolute_distance_to_zone(spot, float(candidate["low"]), float(candidate["high"]))
                / selected_atr,
                2,
            ),
        }
        for candidate in candidates
    ]


def _same_order_block(left: dict[str, Any] | None, right: dict[str, Any] | None) -> bool:
    if not left or not right:
        return False
    return (
        left.get("source_timeframe") == right.get("source_timeframe")
        and abs(float(left["low"]) - float(right["low"])) < 1e-8
        and abs(float(left["high"]) - float(right["high"])) < 1e-8
    )


def _breakout_phase(
    frame: pd.DataFrame,
    *,
    breakout_zone: dict[str, Any] | None,
    breakout_level: float | None,
    trade_readiness: str | None,
) -> dict[str, Any]:
    if trade_readiness == "RECOMMENDED":
        return {"state": "ENTRY_READY", "accepted_at": None, "retested_at": None}
    if not breakout_zone or breakout_level is None or frame.empty:
        return {"state": "NO_STRUCTURE", "accepted_at": None, "retested_at": None}

    level = float(breakout_level)
    zone_low = float(breakout_zone["lower"])
    recent = frame.tail(min(len(frame), 80)).reset_index(drop=True)
    accepted_index: int | None = None
    for index, row in recent.iterrows():
        previous_close = float(recent.iloc[index - 1]["close"]) if index > 0 else None
        if float(row["close"]) > level and (previous_close is None or previous_close <= level):
            accepted_index = index

    latest_close = float(recent.iloc[-1]["close"])
    if accepted_index is None:
        return {"state": "CANDIDATE", "accepted_at": None, "retested_at": None}

    accepted_raw = recent.iloc[accepted_index].get("date")
    accepted_at = pd.Timestamp(accepted_raw).isoformat() if accepted_raw is not None else None
    after_acceptance = recent.iloc[accepted_index + 1 :]
    if latest_close < zone_low:
        return {"state": "FAILED_ACCEPTANCE", "accepted_at": accepted_at, "retested_at": None}

    retested_at = None
    for _, row in after_acceptance.iterrows():
        touched = float(row["low"]) <= level and float(row["high"]) >= zone_low
        held = float(row["close"]) >= zone_low
        if touched and held:
            retested_raw = row.get("date")
            retested_at = pd.Timestamp(retested_raw).isoformat() if retested_raw is not None else None

    if retested_at is not None:
        return {"state": "RETEST_HELD", "accepted_at": accepted_at, "retested_at": retested_at}
    return {"state": "ACCEPTED", "accepted_at": accepted_at, "retested_at": None}


def _breakout_origin(
    timeframes: dict[str, dict[str, Any]],
    frames: dict[str, pd.DataFrame],
    timeframe: str,
    spot: float,
) -> dict[str, Any] | None:
    frame = frames.get(timeframe)
    if frame is None or frame.empty:
        return None
    bullish = timeframes.get(timeframe, {}).get("order_blocks", {}).get("bullish_obs", [])
    if not bullish:
        return None
    order_block = min(
        bullish,
        key=lambda item: item.get("source_event", {}).get("recency_bars", 10**9),
    )
    return _decorate_order_block(
        order_block,
        source_timeframe=timeframe,
        spot=spot,
        frame=frame,
        source_kind="BREAKOUT_ORIGIN",
    )


def _liquidity_event_map(timeframes: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    output: dict[str, dict[str, Any]] = {}
    for timeframe in TIMEFRAME_ORDER:
        sweep = timeframes.get(timeframe, {}).get("liquidity_sweeps", {})
        events = [
            event
            for event in (sweep.get("latest_sweep_high"), sweep.get("latest_sweep_low"))
            if event is not None
        ]
        events.sort(key=lambda event: event.get("confirmed_at", ""), reverse=True)
        output[timeframe] = {
            "status": "available" if events else "unavailable",
            "events": events,
            "active_count": sum(event.get("lifecycle") == "ACTIVE" for event in events),
        }
    return output


def _ema_uptrend(timeframe: dict[str, Any]) -> bool:
    ema = timeframe.get("indicators", {}).get("ema", {})
    if ema.get("state") == "BULLISH_STACK":
        return True
    price, ema20, ema50 = ema.get("price"), ema.get("20"), ema.get("50")
    if price is None:
        price = timeframe.get("indicators", {}).get("price")
    return bool(
        price is not None
        and ema20 is not None
        and ema50 is not None
        and float(price) > float(ema20) > float(ema50)
    )


def _active_bullish_sweep(timeframe: dict[str, Any]) -> dict[str, Any] | None:
    event = timeframe.get("liquidity_sweeps", {}).get("latest_sweep_low")
    if not event:
        return None
    if event.get("direction") != "bullish" or event.get("lifecycle") != "ACTIVE":
        return None
    return event


def _support_anchor(
    timeframes: dict[str, dict[str, Any]],
    trade_plans: dict[str, dict[str, Any]],
    price_plan: dict[str, Any],
    *,
    spot: float,
) -> dict[str, Any] | None:
    candidates: list[dict[str, Any]] = []
    for timeframe in ("1w", "1m"):
        analysis = timeframes.get(timeframe, {})
        location = analysis.get("price_location", {}).get("status")
        plan = trade_plans.get(timeframe, {})
        level = plan.get("buying_zone")
        if location not in SUPPORT_LOCATIONS or not level:
            continue
        lower, upper = float(level["lower"]), float(level["upper"])
        live_distance = _distance_to_zone(spot, lower, upper)
        maximum_distance = 3.5 if timeframe == "1m" else 2.0
        if live_distance > maximum_distance:
            continue
        candidates.append(
            {
                "source": "TIMEFRAME_SUPPORT",
                "timeframe": timeframe,
                "location": location,
                "lower": lower,
                "upper": upper,
                "center": float(level["center"]),
                "invalidation_level": plan.get("invalid_below"),
                "atr_buffer": float(level.get("atr_buffer") or plan.get("atr_buffer") or 0),
                "quality_score": level.get("quality_score"),
                "quality_grade": level.get("quality_grade"),
                "lifecycle": level.get("lifecycle"),
                "distance_pct": round(live_distance, 2),
            }
        )

    if candidates:
        return min(candidates, key=lambda item: float(item.get("distance_pct") or 10**9))

    major = price_plan.get("major_support_zone")
    if not major:
        return None
    interaction = major.get("interaction_state")
    distance = _distance_to_zone(spot, float(major["lower"]), float(major["upper"]))
    has_htf = any(item in {"1m", "1w"} for item in major.get("timeframes", []))
    if not has_htf or (interaction != "TESTING" and distance > 2.0):
        return None
    return {
        "source": "MAJOR_STRUCTURAL_SUPPORT",
        "timeframe": "1m+1w",
        "location": "AT_SUPPORT" if interaction == "TESTING" else "NEAR_SUPPORT",
        "lower": float(major["lower"]),
        "upper": float(major["upper"]),
        "center": float(major["center"]),
        "invalidation_level": price_plan.get("bullish_invalidation"),
        "atr_buffer": 0.0,
        "quality_score": major.get("strength_score"),
        "quality_grade": major.get("grade"),
        "lifecycle": major.get("lifecycle") or major.get("acceptance_state"),
        "distance_pct": round(distance, 2),
    }


def _sweep_matches_anchor(event: dict[str, Any], anchor: dict[str, Any], hourly_atr: float) -> bool:
    tolerance = max(float(anchor.get("atr_buffer") or 0), hourly_atr * 0.35)
    lower = float(anchor["lower"]) - tolerance
    upper = float(anchor["upper"]) + tolerance
    sweep_low = float(event.get("sweep_candle", {}).get("low", event.get("ref_price", 0)))
    reference = float(event.get("ref_price", sweep_low))
    return sweep_low <= upper and reference >= lower


def _pullback_targets(
    professional_levels: dict[str, Any],
    *,
    entry: float | None,
    stop: float | None,
) -> list[dict[str, Any]]:
    if entry is None:
        return []
    price_plan = professional_levels.get("price_plan", {})
    trade_plans = professional_levels.get("timeframe_trade_map", {})
    raw: list[tuple[float, str]] = []
    for timeframe in ("1h", "1d", "1w", "1m"):
        zone = trade_plans.get(timeframe, {}).get("resistance_zone")
        if zone:
            raw.append((float(zone["lower"]), timeframe))
    for key, label in (
        ("execution_resistance_zone", "execution"),
        ("backup_resistance_zone", "backup"),
        ("major_resistance_zone", "major"),
    ):
        zone = price_plan.get(key)
        if zone:
            raw.append((float(zone["lower"]), label))
    for projection in price_plan.get("projection_targets", []):
        raw.append((float(projection["price"]), "projection"))

    risk = entry - stop if stop is not None else None
    targets: list[dict[str, Any]] = []
    for price, source in sorted(raw):
        if price <= entry:
            continue
        if any(abs(price - item["price"]) / price <= 0.003 for item in targets):
            continue
        targets.append(
            {
                "price": round(price, 2),
                "source": source,
                "risk_reward": round((price - entry) / risk, 2) if risk and risk > 0 else None,
            }
        )
        if len(targets) == 3:
            break
    return targets


def _build_pullback_model(
    frames: dict[str, pd.DataFrame],
    timeframes: dict[str, dict[str, Any]],
    professional_levels: dict[str, Any],
) -> dict[str, Any]:
    """Build the user's long-only HTF-support pullback workflow.

    This is deliberately a staged setup model, not a generic directional
    verdict. It never relabels a breakout extension as a pullback entry and
    only releases an entry after a fresh, active 1H sell-side liquidity sweep
    has confirmed on a closed candle near Monthly/Weekly support.
    """
    price_plan = professional_levels.get("price_plan", {})
    trade_plans = professional_levels.get("timeframe_trade_map", {})
    monthly = timeframes.get("1m", {})
    weekly = timeframes.get("1w", {})
    daily = timeframes.get("1d", {})
    hourly = timeframes.get("1h", {})
    hourly_plan = trade_plans.get("1h", {})
    hourly_frame = frames.get("1h")
    spot = (
        float(hourly_frame["close"].iloc[-1])
        if hourly_frame is not None and not hourly_frame.empty
        else float(price_plan.get("current_price") or 0)
    )
    hourly_atr = _latest_atr(hourly_frame, spot) if hourly_frame is not None else max(spot * 0.01, 0.01)

    monthly_uptrend = monthly.get("market_structure", {}).get("status") == "bullish" or _ema_uptrend(monthly)
    weekly_uptrend = weekly.get("market_structure", {}).get("status") == "bullish" or _ema_uptrend(weekly)
    htf_uptrend = monthly_uptrend or weekly_uptrend
    anchor = _support_anchor(timeframes, trade_plans, price_plan, spot=spot)
    major_support_route = bool(anchor and anchor.get("source") == "MAJOR_STRUCTURAL_SUPPORT")
    daily_structure = daily.get("market_structure", {}).get("status", "insufficient")
    daily_location = daily.get("price_location", {}).get("status", "insufficient")
    hourly_location = hourly.get("price_location", {}).get("status", "insufficient")
    sideways = price_plan.get("market_mode") == "RANGE"
    at_resistance = daily_location in RESISTANCE_LOCATIONS or hourly_location in RESISTANCE_LOCATIONS
    sweep = _active_bullish_sweep(hourly)
    sweep_fresh = bool(
        sweep and int(sweep.get("recency_bars", 10**9)) <= PULLBACK_SWEEP_MAX_RECENCY_BARS
    )
    sweep_at_anchor = bool(sweep and anchor and _sweep_matches_anchor(sweep, anchor, hourly_atr))
    relative_volume = hourly_plan.get("relative_volume")
    volume_confirmed = bool(
        relative_volume is not None and float(relative_volume) >= PULLBACK_MIN_RELATIVE_VOLUME
    )
    hourly_not_bearish = hourly.get("market_structure", {}).get("status") != "bearish"
    daily_reversal_confirmed = daily_structure == "bullish" or any(
        pattern.get("direction") == "BULLISH" and pattern.get("context_validated")
        for pattern in daily.get("candlestick_patterns", [])
    )

    entry_reference = float(sweep["confirmation_candle"]["close"]) if sweep_fresh and sweep_at_anchor else None
    sweep_low = float(sweep["sweep_candle"]["low"]) if entry_reference is not None else None
    trade_stop = round(sweep_low - hourly_atr * ATR_BUFFER_MULTIPLIER, 2) if sweep_low is not None else None
    max_chase = round(entry_reference + hourly_atr * 0.25, 2) if entry_reference is not None else None
    targets = _pullback_targets(professional_levels, entry=entry_reference, stop=trade_stop)
    first_valid_target = next(
        (target for target in targets if (target.get("risk_reward") or 0) >= PULLBACK_MIN_RISK_REWARD),
        None,
    )
    reward_gate = first_valid_target is not None
    reversal_route_ready = htf_uptrend or (major_support_route and daily_reversal_confirmed)
    setup_ready = all(
        (
            anchor is not None,
            reversal_route_ready,
            not sideways,
            sweep_fresh,
            sweep_at_anchor,
            volume_confirmed,
            hourly_not_bearish,
            reward_gate,
            max_chase is not None and spot <= max_chase,
        )
    )

    if sideways:
        state = "AVOID_SIDEWAYS"
        action = "No entry. The market is range-bound; wait for a directional higher-timeframe structure."
    elif at_resistance and anchor is None:
        state = "NO_FRESH_ENTRY"
        action = "Price is near resistance, not at the planned HTF pullback zone. Do not chase this move."
    elif not htf_uptrend and not major_support_route:
        state = "WAIT_FOR_HTF_TREND"
        action = "No bullish Monthly/Weekly trend or qualifying major-support reversal route is available."
    elif anchor is None:
        state = "WAIT_FOR_PULLBACK"
        action = "Trend route is valid, but price has not reached a Monthly/Weekly support anchor."
    elif major_support_route and not daily_reversal_confirmed and not htf_uptrend:
        state = "WAIT_FOR_DAILY_REVERSAL"
        action = "Major support is being tested without an established HTF uptrend. Wait for Daily bullish reversal evidence."
    elif not sweep_fresh or not sweep_at_anchor:
        state = "WAIT_FOR_1H_SWEEP"
        action = "HTF pullback zone is identified. Wait for a fresh 1H bullish liquidity sweep and its confirmation close."
    elif not volume_confirmed:
        state = "WAIT_FOR_VOLUME"
        action = "The 1H sweep confirmed, but volume is below the required 1.0× Volume MA20 gate."
    elif not hourly_not_bearish:
        state = "WAIT_FOR_1H_STRUCTURE"
        action = "The sweep exists, but 1H structure is still bearish. Wait for a bullish structure change."
    elif not reward_gate:
        state = "REWARD_TOO_SMALL"
        action = "The next resistance does not offer the required 1:2 reward:risk. Skip the entry."
    elif max_chase is not None and spot > max_chase:
        state = "MISSED_ENTRY_DO_NOT_CHASE"
        action = "The confirmed entry area has already moved away. Wait for a new pullback instead of chasing."
    elif setup_ready:
        state = "ENTRY_READY"
        action = "Fresh 1H sweep, HTF support, volume, structure and reward:risk gates passed on closed candles."
    else:
        state = "WATCH"
        action = "The pullback setup is incomplete. Keep the entry locked until every mandatory gate passes."

    daily_sweep = _active_bullish_sweep(daily)
    daily_trail_confirmed = bool(
        daily_sweep
        and daily_structure != "bearish"
        and daily_location != "BREAKDOWN"
        and daily_sweep.get("lifecycle") == "ACTIVE"
        and int(daily_sweep.get("recency_bars", 10**9)) <= PULLBACK_DAILY_SWEEP_MAX_RECENCY_BARS
    )
    route = (
        "UPTREND_PULLBACK"
        if htf_uptrend
        else "MAJOR_SUPPORT_REVERSAL"
        if major_support_route
        else "UNQUALIFIED"
    )
    return {
        "strategy_version": "jovado-pullback-style-1.0.0",
        "style": "LONG_ONLY_HTF_SUPPORT_PULLBACK",
        "state": state,
        "action": action,
        "fresh_entry_allowed": setup_ready,
        "closed_candles_only": True,
        "route": route,
        "current_price": round(spot, 2),
        "anchor": anchor,
        "gates": {
            "htf_uptrend": {"passed": htf_uptrend, "monthly": monthly_uptrend, "weekly": weekly_uptrend},
            "htf_support": {"passed": anchor is not None},
            "not_sideways": {"passed": not sideways, "market_mode": price_plan.get("market_mode")},
            "fresh_1h_bullish_sweep": {
                "passed": sweep_fresh and sweep_at_anchor,
                "max_recency_bars": PULLBACK_SWEEP_MAX_RECENCY_BARS,
            },
            "volume": {
                "passed": volume_confirmed,
                "relative_volume": relative_volume,
                "minimum": PULLBACK_MIN_RELATIVE_VOLUME,
            },
            "hourly_structure": {
                "passed": hourly_not_bearish,
                "status": hourly.get("market_structure", {}).get("status"),
            },
            "reward_risk": {
                "passed": reward_gate,
                "minimum": PULLBACK_MIN_RISK_REWARD,
            },
        },
        "hourly_sweep": sweep if sweep_fresh and sweep_at_anchor else None,
        "entry_plan": {
            "state": "READY" if setup_ready else "LOCKED",
            "entry_after_1h_close": round(entry_reference, 2) if setup_ready and entry_reference is not None else None,
            "maximum_chase_price": max_chase if setup_ready else None,
            "trade_stop": trade_stop if setup_ready else None,
            "thesis_invalidation": anchor.get("invalidation_level") if anchor else None,
            "targets": targets if setup_ready else [],
        },
        "management_plan": {
            "state": "TRAIL_ON_DAILY_CLOSE" if daily_trail_confirmed else "WAIT_FOR_DAILY_CONFIRMATION",
            "daily_sweep": daily_sweep,
            "maximum_sweep_recency_bars": PULLBACK_DAILY_SWEEP_MAX_RECENCY_BARS,
            "rule": (
                "After a confirmed Daily bullish sweep/reclaim, trail below the latest confirmed Daily higher low; never widen the original stop."
                if daily_trail_confirmed
                else "Keep the initial 1H sweep stop until a Daily bullish sweep/reclaim closes and support remains valid."
            ),
        },
        "existing_trade_note": (
            "Fresh-entry status does not manage an existing position. Record the actual entry before calculating a personal trailing stop."
        ),
    }


def build_market_playbook(
    frames: dict[str, pd.DataFrame],
    timeframes: dict[str, dict[str, Any]],
    professional_levels: dict[str, Any],
) -> dict[str, Any]:
    price_plan = professional_levels.get("price_plan", {})
    market_mode = price_plan.get("market_mode", "UNKNOWN")
    trade_plans = professional_levels.get("timeframe_trade_map", {})
    order_block_map: dict[str, dict[str, Any]] = {}

    for timeframe in TIMEFRAME_ORDER:
        frame = frames.get(timeframe)
        if frame is None or frame.empty:
            order_block_map[timeframe] = {
                "status": "unavailable",
                "market_mode": market_mode,
                "recommended_route": "WAIT_FOR_STRUCTURE",
                "route_detail": "No confirmed candles are available for this timeframe.",
                "breakout_phase": "NO_STRUCTURE",
                "accepted_at": None,
                "retested_at": None,
                "breakout_origin": None,
                "retest_demand": None,
                "deep_htf_demand": None,
                "nearest_htf_supply": None,
                "breakout_level": None,
                "breakout_retest_zone": None,
                "ema20": None,
                "ema20_confluence": False,
                "demand_sr_confluence": False,
                "supply_sr_confluence": False,
            }
            continue
        spot = float(frame["close"].iloc[-1])
        higher = HIGHER_TIMEFRAMES[timeframe]
        candidate_timeframes = tuple(dict.fromkeys((*higher, timeframe)))
        all_demand = _available_order_blocks(
            timeframes,
            frames,
            candidate_timeframes=candidate_timeframes,
            side="demand",
            spot=spot,
            selected_timeframe=timeframe,
        )
        higher_demand = _available_order_blocks(
            timeframes,
            frames,
            candidate_timeframes=higher,
            side="demand",
            spot=spot,
            selected_timeframe=timeframe,
        )
        supply = _available_order_blocks(
            timeframes,
            frames,
            candidate_timeframes=higher,
            side="supply",
            spot=spot,
            selected_timeframe=timeframe,
        )
        if not supply:
            supply = _available_order_blocks(
                timeframes,
                frames,
                candidate_timeframes=(timeframe,),
                side="supply",
                spot=spot,
                selected_timeframe=timeframe,
            )
        all_demand = _with_execution_distance(all_demand, selected_frame=frame, spot=spot)
        higher_demand = _with_execution_distance(higher_demand, selected_frame=frame, spot=spot)
        continuation_demand = next(
            (
                candidate
                for candidate in all_demand
                if candidate["distance_atr"] <= CONTINUATION_MAX_DISTANCE_ATR
            ),
            None,
        )
        deep_htf_demand = next(
            (candidate for candidate in higher_demand if not _same_order_block(candidate, continuation_demand)),
            None,
        )
        nearest_supply = supply[0] if supply else None
        origin = _breakout_origin(timeframes, frames, timeframe, spot)
        timeframe_trade = trade_plans.get(timeframe, {})
        breakout_zone = timeframe_trade.get("resistance_zone")
        breakout_level = timeframe_trade.get("bullish_above")
        breakout_phase = _breakout_phase(
            frame,
            breakout_zone=breakout_zone,
            breakout_level=breakout_level,
            trade_readiness=timeframe_trade.get("trade_readiness"),
        )
        ema20 = timeframes.get(timeframe, {}).get("indicators", {}).get("ema", {}).get("20")
        ema20_confluence = bool(
            continuation_demand
            and ema20 is not None
            and float(continuation_demand["low"]) <= float(ema20) <= float(continuation_demand["high"])
        )
        if timeframe_trade.get("trade_readiness") == "RECOMMENDED":
            route = "ENTRY_READY"
            route_detail = "Closed-candle trigger, volume, trend and reward:risk gates passed."
        elif breakout_phase["state"] == "FAILED_ACCEPTANCE":
            route = "FAILED_BREAKOUT"
            route_detail = "Price closed back below the breakout zone. Do not treat this as a valid retest; wait for structure to rebuild."
        elif breakout_phase["state"] == "RETEST_HELD":
            route = "WAIT_FOR_TRIGGER"
            route_detail = "The accepted breakout retest held. Entry remains locked until a bullish trigger and volume confirmation close."
        elif breakout_phase["state"] == "ACCEPTED":
            route = "WAIT_FOR_RETEST"
            route_detail = "A candle accepted above resistance. Do not chase; wait for price to retest the primary zone and hold."
        elif market_mode in {"BREAKOUT", "PRICE_DISCOVERY"}:
            route = "WAIT_FOR_ACCEPTANCE"
            route_detail = "Breakout is only a candidate on this timeframe. A candle must first close above the acceptance level."
        elif continuation_demand:
            route = "PULLBACK_TO_DEMAND_OB"
            route_detail = "Wait for price to enter the nearby continuation demand block and confirm a bullish reaction."
        else:
            route = "WAIT_FOR_STRUCTURE"
            route_detail = "No nearby order-block entry route is available. Any distant HTF demand is structural support, not a current entry plan."

        order_block_map[timeframe] = {
            "status": "ready",
            "market_mode": market_mode,
            "recommended_route": route,
            "route_detail": route_detail,
            "breakout_phase": breakout_phase["state"],
            "accepted_at": breakout_phase["accepted_at"],
            "retested_at": breakout_phase["retested_at"],
            "breakout_origin": origin,
            "retest_demand": continuation_demand,
            "deep_htf_demand": deep_htf_demand,
            "nearest_htf_supply": nearest_supply,
            "breakout_level": breakout_level,
            "breakout_retest_zone": (
                {"lower": breakout_zone["lower"], "upper": timeframe_trade.get("bullish_above")}
                if breakout_zone and timeframe_trade.get("bullish_above") is not None
                else None
            ),
            "ema20": ema20,
            "ema20_confluence": ema20_confluence,
            "demand_sr_confluence": _overlaps(continuation_demand, price_plan.get("execution_support_zone")),
            "supply_sr_confluence": _overlaps(nearest_supply, price_plan.get("major_resistance_zone")),
        }

    return {
        "engine_version": "jovado-market-playbook-1.2.0",
        "closed_candles_only": True,
        "market_mode": market_mode,
        "market_mode_reason": price_plan.get("market_mode_reason"),
        "order_block_map": order_block_map,
        "liquidity_event_map": _liquidity_event_map(timeframes),
        "pullback_model": _build_pullback_model(frames, timeframes, professional_levels),
    }
