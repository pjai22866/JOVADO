"""Wilder RSI screening over completed NSE candle closes."""

from app.domains.research_v2.indicators import wilder_rsi
from app.domains.technical_screener.sma import valid_close

RSI_PERIOD = 14
RSI_FAST_PERIOD = 7
RSI_HISTORY_SESSIONS = 120
RSI_HISTORY_HOURS = 120

_SCREENSHOT_RULES = {
    "above_70": ("Overbought", "RSI {period} is above 70 on the latest completed candle."),
    "overbought_falling": ("Overbought Falling", "RSI {period} is still above 70 and fell from the previous completed candle."),
    "cross_below_50": ("Cross Below Central Line (50)", "RSI {period} crossed from at or above 50 to below 50 on the latest completed candle."),
    "overbought_streak": ("Overbought for 4+ Candles", "RSI {period} is above 70 on each of the last four completed candles."),
    "below_30": ("Oversold", "RSI {period} is below 30 on the latest completed candle."),
    "bullish_swing_rejection": ("Bullish Swing Rejection", "RSI {period} rose above 30 after being oversold, held above 30 on a pullback and just broke its recovery high."),
}

RSI_CONDITIONS = {
    **{
        f"{prefix}_{rule}": (f"{group} {title}", group, description.format(period=period))
        for prefix, group, period in (("rsi", "RSI", RSI_PERIOD), ("rsi_fast", "RSI Fast", RSI_FAST_PERIOD))
        for rule, (title, description) in _SCREENSHOT_RULES.items()
    },
    "rsi_above_60": ("RSI Above 60", "RSI Levels", "RSI 14 is strictly above 60 on the latest completed candle."),
    "rsi_below_40": ("RSI Below 40", "RSI Levels", "RSI 14 is strictly below 40 on the latest completed candle."),
    "rsi_cross_above_60": ("RSI Crosses Above 60", "RSI Crossovers", "Previous RSI 14 was at or below 60 and the latest completed candle is above 60."),
    "rsi_cross_above_50": ("RSI Crosses Above 50", "RSI Crossovers", "Previous RSI 14 was at or below 50 and the latest completed candle is above 50."),
    "rsi_cross_below_40": ("RSI Crosses Below 40", "RSI Crossovers", "Previous RSI 14 was at or above 40 and the latest completed candle is below 40."),
}


def rsi_period(condition):
    return RSI_FAST_PERIOD if condition.startswith("rsi_fast_") else RSI_PERIOD


def _bullish_swing_rejection(levels):
    was_oversold = False
    recovery_high = None
    pulled_back = False
    for index, level in enumerate(levels):
        if level <= 30:
            was_oversold = level < 30 or (was_oversold and recovery_high is None)
            recovery_high = None
            pulled_back = False
        elif was_oversold:
            if recovery_high is None:
                recovery_high = level
            elif level < recovery_high:
                pulled_back = True
            elif level > recovery_high:
                if pulled_back:
                    if index == len(levels) - 1:
                        return True
                    was_oversold = False
                    recovery_high = None
                    pulled_back = False
                else:
                    recovery_high = level
    return False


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
    period = rsi_period(condition)
    rule = condition.removeprefix("rsi_fast_" if period == RSI_FAST_PERIOD else "rsi_")
    crossover = rule.startswith("cross_")
    minimum_levels = {
        "overbought_falling": 2,
        "overbought_streak": 4,
        "bullish_swing_rejection": 4,
    }.get(rule, 2 if crossover else 1)
    minimum = max(history_required, period + minimum_levels)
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
    if prior_is_flat and (minimum_levels > 1 or values[-1] == values[0]):
        result["reason"] = "RSI has no price change in the required history."
        return result

    series = wilder_rsi(values, period)
    previous, current = series[-2:]
    if prior_is_flat:
        previous = None
    # Ignore floating-point noise at exact RSI thresholds.
    current_level = round(current, 12)
    if crossover:
        previous_level = round(previous, 12)
        direction, threshold = rule.removeprefix("cross_").split("_")
        threshold = int(threshold)
        matched = (previous_level <= threshold < current_level if direction == "above"
                   else previous_level >= threshold > current_level)
    elif rule == "overbought_falling":
        matched = current_level > 70 and current_level < round(previous, 12)
    elif rule == "overbought_streak":
        matched = all(round(level, 12) > 70 for level in series[-4:])
    elif rule == "bullish_swing_rejection":
        matched = _bullish_swing_rejection([round(level, 12) for level in series[period:]])
    else:
        direction, threshold = rule.split("_")
        matched = current_level > int(threshold) if direction == "above" else current_level < int(threshold)
    return {
        **result, "rsi": current, "previous_rsi": previous,
        "status": "MATCH" if matched else "NO_MATCH",
    }
