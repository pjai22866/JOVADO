"""Legacy-compatible multi-timeframe feature report over frozen candles.

This module never fetches data. It ports the already-copied Quantora Trend
Analyzer and Smart Engine onto JOVADO's canonical, closed-candle bundle.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd

from app.domains.chart_intelligence.contracts import (
    AnalysisReport,
    FrozenAnalysisInput,
    SeriesStatus,
    Timeframe,
)
from app.domains.chart_intelligence.engine import analyze_frozen_input
from app.domains.chart_intelligence.levels_v2 import build_level_map
from app.domains.chart_intelligence.market_playbook import build_market_playbook
from app.engines.research import trend_analyzer as legacy_trend
from app.engines.smart_engine.signal_engine import SmartSignalEngine
from app.engines.smart_engine.trade_setup import TradeSetupGenerator

ADVANCED_ENGINE_VERSION = "jovado-legacy-criteria-0.2.0"
ADVANCED_RULE_VERSION = "quantora-trend-analyzer-compat-v1"

TIMEFRAME_TO_LEGACY = {
    Timeframe.MONTHLY: "1m",
    Timeframe.WEEKLY: "1w",
    Timeframe.DAILY: "1d",
    Timeframe.HOURLY: "1h",
    Timeframe.FIFTEEN_MINUTES: "15m",
}


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, np.generic):
        return value.item()
    if value is pd.NA or (isinstance(value, float) and np.isnan(value)):
        return None
    return value


def _series_frame(series) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "date": candle.closed_at,
                "open": float(candle.open),
                "high": float(candle.high),
                "low": float(candle.low),
                "close": float(candle.close),
                "volume": float(candle.volume) if candle.volume is not None else np.nan,
            }
            for candle in series.candles
        ]
    )


def _directional_indicators(df: pd.DataFrame, period: int = 14) -> dict[str, float | str | None]:
    if len(df) < period * 3:
        return {"adx": None, "di_plus": None, "di_minus": None, "direction": "UNKNOWN"}
    high, low, close = df["high"], df["low"], df["close"]
    up_move = (high - high.shift(1)).to_numpy()
    down_move = (low.shift(1) - low).to_numpy()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    tr = pd.concat(
        [high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1
    ).max(axis=1).to_numpy()
    atr = legacy_trend._wilder_smooth(tr, period)
    plus_smoothed = legacy_trend._wilder_smooth(plus_dm, period)
    minus_smoothed = legacy_trend._wilder_smooth(minus_dm, period)
    with np.errstate(divide="ignore", invalid="ignore"):
        plus_di = 100 * plus_smoothed / atr
        minus_di = 100 * minus_smoothed / atr
        dx = 100 * np.abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = legacy_trend._wilder_smooth(dx, period)
    values = (float(adx[-1]), float(plus_di[-1]), float(minus_di[-1]))
    if any(np.isnan(value) for value in values):
        return {"adx": None, "di_plus": None, "di_minus": None, "direction": "UNKNOWN"}
    return {
        "adx": round(values[0], 2),
        "di_plus": round(values[1], 2),
        "di_minus": round(values[2], 2),
        "direction": "BULLISH" if values[1] > values[2] else "BEARISH",
    }


def _primitive_indicators(df: pd.DataFrame, checks: dict[str, Any]) -> dict[str, Any]:
    close = df["close"]
    ema = {
        str(period): round(float(close.ewm(span=period, adjust=False).mean().iloc[-1]), 2)
        if len(df) >= period
        else None
        for period in (20, 50, 200)
    }
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd_series = ema12 - ema26
    signal_series = macd_series.ewm(span=9, adjust=False).mean()
    macd = None
    if len(df) >= 35:
        macd = {
            "value": round(float(macd_series.iloc[-1]), 3),
            "signal": round(float(signal_series.iloc[-1]), 3),
            "histogram": round(float((macd_series - signal_series).iloc[-1]), 3),
        }
    atr = legacy_trend._atr(df, 14)
    atr_now = None if len(df) < 14 or pd.isna(atr.iloc[-1]) else round(float(atr.iloc[-1]), 3)
    obv_state = "UNAVAILABLE"
    obv_value = None
    if "volume" in df and not df["volume"].isna().all():
        signed = np.sign(close.diff().fillna(0)) * df["volume"].fillna(0)
        obv = signed.cumsum()
        obv_value = round(float(obv.iloc[-1]), 2)
        if len(obv) >= 6:
            obv_state = "RISING" if obv.iloc[-1] > obv.iloc[-6] else "FALLING"
    current_price = round(float(close.iloc[-1]), 2)
    if all(ema[str(period)] is not None for period in (20, 50, 200)):
        if current_price > ema["20"] > ema["50"] > ema["200"]:
            ema_state = "BULLISH_STACK"
        elif current_price < ema["20"] < ema["50"] < ema["200"]:
            ema_state = "BEARISH_STACK"
        else:
            ema_state = "MIXED"
    else:
        ema_state = "PARTIAL"
    return {
        "price": current_price,
        "ema": {**ema, "state": ema_state},
        "rsi": checks["rsi_room"].get("rsi"),
        "directional": _directional_indicators(df),
        "atr_14": atr_now,
        "macd": macd,
        "obv": {"value": obv_value, "state": obv_state},
        "relative_volume": checks["volume"].get("relative_volume"),
    }


def _candlestick_patterns(df: pd.DataFrame, timeframe: str, price_location: dict[str, Any]) -> list[dict[str, Any]]:
    if len(df) < 2:
        return []
    current, previous = df.iloc[-1], df.iloc[-2]
    candle_range = float(current["high"] - current["low"])
    body = abs(float(current["close"] - current["open"]))
    upper_wick = float(current["high"] - max(current["open"], current["close"]))
    lower_wick = float(min(current["open"], current["close"]) - current["low"])
    detected: list[tuple[str, str]] = []
    if current["high"] < previous["high"] and current["low"] > previous["low"]:
        detected.append(("INSIDE_BAR", "NEUTRAL"))
    if current["close"] > current["open"] and previous["close"] < previous["open"]:
        if current["open"] <= previous["close"] and current["close"] >= previous["open"]:
            detected.append(("BULLISH_ENGULFING", "BULLISH"))
    if current["close"] < current["open"] and previous["close"] > previous["open"]:
        if current["open"] >= previous["close"] and current["close"] <= previous["open"]:
            detected.append(("BEARISH_ENGULFING", "BEARISH"))
    if candle_range > 0 and body / candle_range <= 0.1:
        detected.append(("DOJI", "NEUTRAL"))
    if body > 0 and lower_wick >= body * 2 and upper_wick <= body:
        detected.append(("BULLISH_PIN_BAR", "BULLISH"))
    if body > 0 and upper_wick >= body * 2 and lower_wick <= body:
        detected.append(("BEARISH_PIN_BAR", "BEARISH"))

    location = price_location.get("status", "UNKNOWN")
    contextual_locations = {
        "AT_SUPPORT",
        "NEAR_SUPPORT",
        "AT_RESISTANCE",
        "NEAR_RESISTANCE",
        "RETEST",
        "BREAKOUT",
        "BREAKDOWN",
    }
    return [
        {
            "pattern": pattern,
            "direction": direction,
            "timeframe": timeframe,
            "closed_at": pd.Timestamp(current["date"]).isoformat(),
            "context_status": location,
            "context_validated": location in contextual_locations,
        }
        for pattern, direction in detected
    ]


def _unavailable_check(reason: str) -> dict[str, str]:
    return {"status": "insufficient", "detail": reason, "confidence": "n/a"}


def _timeframe_criteria(df: pd.DataFrame, timeframe: str) -> dict[str, Any]:
    sr = legacy_trend._check_sr_proximity(df, timeframe)
    structure = legacy_trend._check_market_structure(df, timeframe)
    order_blocks = legacy_trend._check_order_blocks(df, timeframe)
    premium_discount = legacy_trend._check_premium_discount(df, timeframe)
    liquidity_sweeps = legacy_trend._check_liquidity_sweeps(df, timeframe)
    price_location = legacy_trend._check_price_location(
        df,
        timeframe,
        sr,
        structure,
        order_blocks,
        premium_discount,
        liquidity_sweeps,
    )
    checks = {
        "sr_proximity": sr,
        "consolidation": legacy_trend._check_consolidation(df, timeframe),
        "volume": legacy_trend._check_volume_confirmation(df, timeframe),
        "adx": legacy_trend._check_adx(df, timeframe),
        "rsi_room": legacy_trend._check_rsi_room(df, timeframe),
        "velocity": legacy_trend._check_velocity(df, timeframe),
        "market_structure": structure,
        "order_blocks": order_blocks,
        "premium_discount": premium_discount,
        "liquidity_sweeps": liquidity_sweeps,
        "price_location": price_location,
    }
    checks["timeframe_summary"] = legacy_trend._check_timeframe_summary(structure, price_location, sr)
    checks["overall"] = legacy_trend._overall(
        checks["sr_proximity"],
        checks["consolidation"],
        checks["volume"],
        checks["adx"],
        checks["rsi_room"],
        checks["velocity"],
    )
    checks["indicators"] = _primitive_indicators(df, checks)
    checks["candlestick_patterns"] = _candlestick_patterns(df, timeframe, price_location)
    checks["chart"] = [
        {
            "time": pd.Timestamp(row.date).isoformat(),
            "open": round(float(row.open), 2),
            "high": round(float(row.high), 2),
            "low": round(float(row.low), 2),
            "close": round(float(row.close), 2),
            "volume": None if pd.isna(row.volume) else round(float(row.volume), 2),
        }
        for row in df.tail(300).itertuples(index=False)
    ]
    return checks


def _smart_daily(df: pd.DataFrame, symbol: str, enabled: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    if not enabled:
        return ({"status": "not_run"}, {"best_fit": "NONE"})
    try:
        analysis = SmartSignalEngine.analyze(df, symbol=symbol)
        setups = TradeSetupGenerator.generate_all(df, analysis)
        return _json_safe(analysis), _json_safe(setups)
    except Exception as exc:
        return (
            {"status": "failed", "reason": f"legacy_smart_engine_error:{type(exc).__name__}"},
            {"best_fit": "NONE"},
        )


def _canonical_trade_map(
    top_down: dict[str, Any],
    setups: dict[str, Any],
    supplemental: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Expose one conservative, auditable outcome without inventing missing inputs."""
    best_fit = str(setups.get("best_fit") or "NONE")
    missing = [name for name, item in supplemental.items() if item.get("status") != "available"]
    candidate = setups.get(best_fit.lower()) if best_fit != "NONE" else None
    if not isinstance(candidate, dict):
        candidate = None

    top_status = str(top_down.get("status") or "UNKNOWN")
    reasons: list[str] = []
    if best_fit == "NONE":
        reasons.append("No legacy setup passed every mandatory rule.")
    if top_status not in {"LONG_SETUP", "SHORT_SETUP"}:
        reasons.append(f"Top-down state is {top_status.replace('_', ' ').lower()}, not a confirmed setup.")
    if missing:
        reasons.append("Supplemental confirmation is incomplete: " + ", ".join(missing) + ".")

    actionable = candidate is not None and top_status in {"LONG_SETUP", "SHORT_SETUP"} and not missing
    direction = candidate.get("direction") if candidate else None
    if actionable and direction in {"BUY", "SELL"}:
        action = direction
        status = "READY"
        reasons.append(f"{best_fit.title()} setup passed with complete confirmation inputs.")
    else:
        action = "WAIT"
        status = "PARTIAL" if missing else "NOT_READY"

    return {
        "status": status,
        "action": action,
        "direction": direction if actionable else None,
        "best_fit": best_fit,
        "entry": candidate.get("entry") if actionable else None,
        "stop": candidate.get("stop") if actionable else None,
        "targets": [candidate.get("target")] if actionable and candidate.get("target") is not None else [],
        "risk_reward": candidate.get("rr") if actionable else None,
        "rules_passed": candidate.get("rules_passed", []) if candidate else [],
        "rules_failed": candidate.get("rules_failed", []) if candidate else [],
        "reasons": reasons,
        "missing_confirmation": missing,
    }


def analyze_advanced_input(
    value: FrozenAnalysisInput,
    *,
    include_smart_legacy: bool = True,
) -> dict[str, Any]:
    foundation: AnalysisReport = analyze_frozen_input(value)
    timeframes: dict[str, dict[str, Any]] = {}
    frames: dict[str, pd.DataFrame] = {}
    daily_frame = pd.DataFrame()

    for series in value.series:
        legacy_tf = TIMEFRAME_TO_LEGACY[series.timeframe]
        if series.status != SeriesStatus.READY:
            missing = _unavailable_check(series.reason or f"series_{series.status.value}")
            timeframes[legacy_tf] = {
                "overall": "insufficient_data",
                "timeframe_summary": missing,
                "market_structure": missing,
                "sr_proximity": missing,
                "indicators": {},
                "candlestick_patterns": [],
            }
            continue
        frame = _series_frame(series)
        frames[legacy_tf] = frame
        timeframes[legacy_tf] = _timeframe_criteria(frame, legacy_tf)
        timeframes[legacy_tf]['session_context'] = {
            'current_session': series.session_window.model_dump(mode='json') if series.session_window else None,
            'quality_flags': list(series.quality_flags),
            'excluded_rows': [item.model_dump(mode='json') for item in series.session_observations],
            'basis': 'continuous_session_only' if series.timeframe in {Timeframe.HOURLY, Timeframe.FIFTEEN_MINUTES} else 'reported_daily_close',
        }
        if series.timeframe == Timeframe.DAILY:
            daily_frame = frame

    legacy_trend._mark_confluence(timeframes)
    top_down = legacy_trend._synthesize_top_down(timeframes)
    professional_levels = build_level_map(frames, timeframes)
    market_playbook = build_market_playbook(frames, timeframes, professional_levels)
    supplemental = {
        "nse_delivery": {"status": "unavailable", "reason": "not_present_in_upstox_ohlcv"},
        "nifty_relative_strength": {
            "status": "unavailable",
            "reason": "benchmark_series_not_in_frozen_input",
        },
        "sector_relative_strength": {
            "status": "unavailable",
            "reason": "sector_database_not_connected_to_this_run",
        },
        "fno_context": {"status": "unavailable", "reason": "derivatives_snapshot_not_in_frozen_input"},
        "seasonality": {"status": "unavailable", "reason": "seasonality_dataset_not_in_frozen_input"},
    }
    smart_analysis, setups = _smart_daily(daily_frame, value.instrument.symbol, include_smart_legacy)
    if smart_analysis.get("status") not in {"failed", "not_run"}:
        smart_analysis["input_status"] = "partial"
        smart_analysis["missing_inputs"] = list(supplemental)
    trade_map = _canonical_trade_map(top_down, setups, supplemental)

    return _json_safe(
        {
            "schema_version": "chart-intelligence.advanced.v1",
            "engine_version": ADVANCED_ENGINE_VERSION,
            "rule_version": ADVANCED_RULE_VERSION,
            "foundation": foundation.model_dump(mode="json"),
            "timeframes": timeframes,
            "top_down_summary": top_down,
            "professional_levels": professional_levels,
            "market_playbook": market_playbook,
            "smart_legacy": smart_analysis,
            "setups": setups,
            "trade_map": trade_map,
            "supplemental": supplemental,
        }
    )
