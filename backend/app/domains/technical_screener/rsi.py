"""Wilder RSI screening over completed NSE candle closes."""

from app.domains.research_v2.indicators import wilder_rsi
from app.domains.technical_screener.sma import valid_close

RSI_PERIOD = 14
RSI_HISTORY_SESSIONS = 120
RSI_HISTORY_HOURS = 120

RSI_CONDITIONS = {
    "rsi_above_70": ("RSI Above 70", "RSI Levels", "RSI 14 is strictly above 70 on the latest completed candle."),
    "rsi_above_60": ("RSI Above 60", "RSI Levels", "RSI 14 is strictly above 60 on the latest completed candle."),
    "rsi_below_40": ("RSI Below 40", "RSI Levels", "RSI 14 is strictly below 40 on the latest completed candle."),
    "rsi_below_30": ("RSI Below 30", "RSI Levels", "RSI 14 is strictly below 30 on the latest completed candle."),
    "rsi_cross_above_60": ("RSI Crosses Above 60", "RSI Crossovers", "Previous RSI 14 was at or below 60 and the latest completed candle is above 60."),
    "rsi_cross_above_50": ("RSI Crosses Above 50", "RSI Crossovers", "Previous RSI 14 was at or below 50 and the latest completed candle is above 50."),
    "rsi_cross_below_50": ("RSI Crosses Below 50", "RSI Crossovers", "Previous RSI 14 was at or above 50 and the latest completed candle is below 50."),
    "rsi_cross_below_40": ("RSI Crosses Below 40", "RSI Crossovers", "Previous RSI 14 was at or above 40 and the latest completed candle is below 40."),
}


def evaluate_rsi(condition, dates, closes, listed):
    sessions = [day for day in dates if listed is None or day >= listed]
    result = evaluate_rsi_closes(condition, [closes.get(day) for day in sessions], unit="daily", dates=sessions)
    return {**result, "close": valid_close(closes.get(dates[-1]))}


def evaluate_rsi_closes(condition, closes, *, unit, history_required=0, dates=None):
    result = {
        "rsi": None,
        "previous_rsi": None,
        "status": "DATA_REQUIRED",
        "reason": None,
    }
    crossover = condition.startswith("rsi_cross")
    minimum = max(history_required, RSI_PERIOD + 1 + int(crossover))
    if len(closes) < minimum:
        scope = " since listing" if dates is not None else ""
        result["reason"] = f"Needs {minimum} completed {unit} closes{scope}."
        return result

    values = [valid_close(close) for close in closes]
    if any(value is None for value in values):
        detail = ""
        if dates is not None:
            missing = [str(day) for day, value in zip(dates, values) if value is None]
            more = f" (+{len(missing) - 3} more)" if len(missing) > 3 else ""
            detail = f": {', '.join(missing[:3])}{more}"
        result["reason"] = f"Missing or invalid {unit} closes{detail}."
        return result

    # A completely flat history has no gains or losses for the RSI ratio.
    # Leave it unevaluated rather than assuming the reference chart's convention.
    prior_is_flat = max(values[:-1]) == min(values[:-1])
    if prior_is_flat and (crossover or values[-1] == values[0]):
        result["reason"] = "RSI has no price change in the required history."
        return result

    previous, current = wilder_rsi(values, RSI_PERIOD)[-2:]
    if prior_is_flat:
        previous = None
    # Ignore floating-point noise at exact RSI thresholds.
    current_level = round(current, 12)
    matched = {
        "rsi_above_70": current_level > 70,
        "rsi_above_60": current_level > 60,
        "rsi_below_40": current_level < 40,
        "rsi_below_30": current_level < 30,
    }
    if crossover:
        previous_level = round(previous, 12)
        matched["rsi_cross_above_60"] = previous_level <= 60 < current_level
        matched["rsi_cross_above_50"] = previous_level <= 50 < current_level
        matched["rsi_cross_below_50"] = previous_level >= 50 > current_level
        matched["rsi_cross_below_40"] = previous_level >= 40 > current_level
    return {
        **result, "rsi": current, "previous_rsi": previous,
        "status": "MATCH" if matched[condition] else "NO_MATCH",
    }
