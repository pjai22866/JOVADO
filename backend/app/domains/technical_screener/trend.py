"""Trend and momentum scans over completed daily candles."""
from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.domains.research_v2.indicators import seeded_ema, true_ranges, wilder_average, wilder_dmi
from app.domains.technical_screener.ohlc import valid_ohlc

TREND_HISTORY_SESSIONS = 150
PIVOT_WING = 2
PIVOT_LOOKBACK = 20
ADX_PERIOD = 14
ATR_PERIOD = 10
ATR_MULTIPLIER = 3
ROC_PERIOD = 12
AO_SHORT = 5
AO_LONG = 34

Metric = Literal["macd", "signal", "histogram", "adx", "plus_di", "minus_di", "supertrend", "ao", "roc"]
Kind = Literal["cross", "level", "band", "divergence", "flip", "saucer", "twin_peak"]

LABELS = {
    "macd": "MACD", "signal": "Signal line", "histogram": "MACD histogram", "adx": "ADX 14",
    "plus_di": "+DI 14", "minus_di": "−DI 14", "supertrend": "Supertrend", "ao": "AO", "roc": "ROC 12 %",
}
GROUPS = {
    "macd": "MACD", "signal": "MACD", "histogram": "MACD",
    "adx": "ADX", "plus_di": "ADX", "minus_di": "ADX", "supertrend": "Supertrend",
    "ao": "Awesome Oscillator", "roc": "Rate of Change",
}
FIRST_INDEX = {
    "macd": 25, "signal": 33, "histogram": 33, "adx": 2 * ADX_PERIOD - 1, "plus_di": ADX_PERIOD,
    "minus_di": ADX_PERIOD, "supertrend": ATR_PERIOD - 1, "ao": AO_LONG - 1, "roc": ROC_PERIOD,
}


@dataclass(frozen=True)
class TrendCondition:
    id: str
    title: str
    description: str
    metric: Metric
    kind: Kind
    side: int = 0
    reference: Metric | None = None
    lower: float = 0
    upper: float = 100

    @property
    def minimum_sessions(self):
        extra = {"cross": 1, "flip": 1, "saucer": 3, "twin_peak": PIVOT_LOOKBACK + 2,
                 "divergence": PIVOT_LOOKBACK + PIVOT_WING}.get(self.kind, 0)
        first = max(FIRST_INDEX[self.metric], FIRST_INDEX[self.reference]) if self.reference else FIRST_INDEX[self.metric]
        return first + 1 + extra

    def card(self):
        return {
            "id": self.id, "title": self.title, "group": GROUPS[self.metric],
            "description": self.description, "value_label": LABELS[self.metric],
            "reference_label": LABELS[self.reference] if self.reference else None,
            "bias": "bullish" if self.side > 0 else "bearish" if self.side < 0 else "neutral",
        }


def _divergences(metric: Metric):
    for side, direction, price, indicator, pivot in (
        (1, "Bullish", "lower", "higher", "low"),
        (-1, "Bearish", "higher", "lower", "high"),
    ):
        label = "Rate of Change" if metric == "roc" else "Awesome Oscillator" if metric == "ao" else LABELS[metric]
        yield TrendCondition(
            f"{metric}_{direction.lower()}_divergence", f"{label} {direction} Divergence",
            f"A newly confirmed {price} price swing {pivot} has a {indicator} {LABELS[metric]} reading than the preceding swing {pivot}.",
            metric, "divergence", side,
        )


TREND_CONDITIONS = {rule.id: rule for rule in (
    TrendCondition("macd_cross_above_signal", "MACD Cross Above Signal Line", "MACD (12, 26) crosses above its 9-period signal line.", "macd", "cross", 1, "signal"),
    TrendCondition("macd_cross_below_signal", "MACD Cross Below Signal Line", "MACD (12, 26) crosses below its 9-period signal line.", "macd", "cross", -1, "signal"),
    TrendCondition("macd_above_zero", "MACD Above Zero Line", "MACD (12, 26) is above zero.", "macd", "level", 1),
    TrendCondition("macd_below_zero", "MACD Below Zero Line", "MACD (12, 26) is below zero.", "macd", "level", -1),
    *_divergences("macd"), *_divergences("histogram"),
    TrendCondition("macd_signal_cross_above_zero", "MACD Signal Line Cross Above Zero", "The 9-period MACD signal line crosses above zero.", "signal", "cross", 1),
    TrendCondition("macd_signal_cross_below_zero", "MACD Signal Line Cross Below Zero", "The 9-period MACD signal line crosses below zero.", "signal", "cross", -1),
    TrendCondition("adx_mild_trending", "ADX Mild Trending Stocks", "ADX 14 is at least 20 and below 25.", "adx", "band", lower=20, upper=25),
    TrendCondition("adx_trending", "ADX Trending Stocks", "ADX 14 is at least 25 and below 40.", "adx", "band", lower=25, upper=40),
    TrendCondition("adx_strong_trending", "ADX Strong Trending Stocks", "ADX 14 is at least 40.", "adx", "band", lower=40, upper=float("inf")),
    TrendCondition("adx_non_trending", "ADX Non Trending Stocks", "ADX 14 is below 20.", "adx", "band", upper=20),
    TrendCondition("pdi_cross_above_mdi", "+DI Cross Above −DI", "+DI 14 crosses above −DI 14.", "plus_di", "cross", 1, "minus_di"),
    TrendCondition("mdi_cross_above_pdi", "−DI Cross Above +DI", "−DI 14 crosses above +DI 14.", "minus_di", "cross", -1, "plus_di"),
    *_divergences("adx"),
    TrendCondition("price_above_supertrend", "Price Above Supertrend", "Close is above Supertrend (10, 3).", "supertrend", "level", 1),
    TrendCondition("price_below_supertrend", "Price Below Supertrend", "Close is below Supertrend (10, 3).", "supertrend", "level", -1),
    TrendCondition("supertrend_bullish_reversal", "Supertrend Bullish Reversal", "Supertrend (10, 3) flips from downtrend to uptrend.", "supertrend", "flip", 1),
    TrendCondition("supertrend_bearish_reversal", "Supertrend Bearish Reversal", "Supertrend (10, 3) flips from uptrend to downtrend.", "supertrend", "flip", -1),
    TrendCondition("ao_bullish_reversal", "Awesome Oscillator Bullish Reversal", "AO (5, 34) crosses above zero.", "ao", "cross", 1),
    TrendCondition("ao_bullish_saucer", "Awesome Oscillator Bullish Saucer", "Two falling AO bars above zero are followed by a rising bar above zero.", "ao", "saucer", 1),
    TrendCondition("ao_bullish_twin_peak", "Awesome Oscillator Bullish Twin Peak", "A higher AO trough below zero is followed by a rising bar, with the setup staying below zero.", "ao", "twin_peak", 1),
    TrendCondition("ao_bearish_reversal", "Awesome Oscillator Bearish Reversal", "AO (5, 34) crosses below zero.", "ao", "cross", -1),
    TrendCondition("ao_bearish_saucer", "Awesome Oscillator Bearish Saucer", "Two rising AO bars below zero are followed by a falling bar below zero.", "ao", "saucer", -1),
    TrendCondition("ao_bearish_twin_peak", "Awesome Oscillator Bearish Twin Peak", "A lower AO peak above zero is followed by a falling bar, with the setup staying above zero.", "ao", "twin_peak", -1),
    *_divergences("ao"),
    TrendCondition("roc_cross_above_zero", "Rate of Change Cross Above Zero", "12-period ROC crosses above zero.", "roc", "cross", 1),
    TrendCondition("roc_cross_below_zero", "Rate of Change Cross Below Zero", "12-period ROC crosses below zero.", "roc", "cross", -1),
    *_divergences("roc"),
)}


def _supertrend(bars):
    upper = lower = None
    direction = -1
    line = [None] * len(bars)
    directions = [None] * len(bars)
    averages = wilder_average(true_ranges(bars), ATR_PERIOD)
    for index in range(ATR_PERIOD - 1, len(bars)):
        current = bars[index]
        center = float((current.high + current.low) / 2)
        spread = ATR_MULTIPLIER * averages[index]
        previous_close = float(bars[index - 1].close)
        basic_upper, basic_lower = center + spread, center - spread
        upper = basic_upper if upper is None or previous_close > upper else min(upper, basic_upper)
        lower = basic_lower if lower is None or previous_close < lower else max(lower, basic_lower)
        close = float(current.close)
        if index > ATR_PERIOD - 1 and direction == -1 and close > upper:
            direction = 1
        elif direction == 1 and close < lower:
            direction = -1
        line[index] = lower if direction == 1 else upper
        directions[index] = direction
    return line, directions


def _indicator(metric, bars):
    if metric in ("macd", "signal", "histogram"):
        closes = [float(bar.close) for bar in bars]
        fast, slow = seeded_ema(closes, 12), seeded_ema(closes, 26)
        macd = [f - s for f, s in zip(fast[25:], slow[25:])]
        signal = seeded_ema(macd, 9)
        return {
            "macd": [None] * 25 + macd,
            "signal": [None] * 25 + signal,
            "histogram": [None] * 33 + [m - s for m, s in zip(macd[8:], signal[8:])],
        }, None
    if metric in ("adx", "plus_di", "minus_di"):
        adx, plus_di, minus_di = wilder_dmi(bars, ADX_PERIOD)
        return {"adx": adx, "plus_di": plus_di, "minus_di": minus_di}, None
    if metric == "supertrend":
        line, direction = _supertrend(bars)
        return {"supertrend": line}, direction
    if metric == "ao":
        mid = [float((bar.high + bar.low) / 2) for bar in bars]
        values = [sum(mid[end - AO_SHORT:end]) / AO_SHORT - sum(mid[end - AO_LONG:end]) / AO_LONG
                  for end in range(AO_LONG, len(mid) + 1)]
        return {"ao": [None] * (AO_LONG - 1) + values}, None
    values = [float((current.close / previous.close - 1) * 100)
              for previous, current in zip(bars, bars[ROC_PERIOD:])]
    return {"roc": [None] * ROC_PERIOD + values}, None


def _strict_low(values, index, wing):
    return all(values[index] < values[other]
               for other in range(index - wing, index + wing + 1) if other != index)


def _divergence(rule, bars, values, dates):
    prices = [bar.low if rule.side == 1 else -bar.high for bar in bars]
    latest = len(bars) - 1 - PIVOT_WING
    if not _strict_low(prices, latest, PIVOT_WING):
        return False, []
    earliest = max(PIVOT_WING, latest - PIVOT_LOOKBACK)
    previous = next((i for i in range(latest - 1, earliest - 1, -1)
                     if _strict_low(prices, i, PIVOT_WING)), None)
    if previous is None:
        return False, []
    pivots = [{"date": dates[i], "price": float(rule.side * prices[i]), "value": values[i]}
              for i in (previous, latest)]
    matched = prices[latest] < prices[previous] and rule.side * (values[latest] - values[previous]) > 0
    return matched, pivots


def _ao_pattern(values, side, kind):
    # Orient both bullish and bearish cases so a rising final bar is confirmation.
    if kind == "saucer":
        first, second, third, fourth = (side * value for value in values[-4:])
        return min(first, second, third, fourth) > 0 and first > second > third < fourth
    segment = [side * value for value in values[-PIVOT_LOOKBACK - 3:]]
    latest = len(segment) - 2
    if max(segment[-3:]) >= 0 or not _strict_low(segment, latest, 1):
        return False
    for previous in range(latest - 1, 0, -1):
        if segment[previous] >= 0:
            break
        if _strict_low(segment, previous, 1):
            return segment[previous] < segment[latest]
    return False


def evaluate_trend(rule: TrendCondition, rows, dates: list[date]):
    bars = [valid_ohlc(row) for row in rows]
    latest = bars[-1] if bars else None
    result = {
        "close": float(latest.close) if latest else None,
        "trend_value": None, "previous_trend_value": None, "trend_reference": None,
        "trend_pivots": [], "status": "DATA_REQUIRED", "reason": None,
    }
    if len(bars) < rule.minimum_sessions:
        return {**result, "reason": f"Needs {rule.minimum_sessions} completed NSE sessions since listing."}
    missing = [str(day) for day, bar in zip(dates, bars) if bar is None]
    if missing:
        more = f" (+{len(missing) - 3} more)" if len(missing) > 3 else ""
        return {**result, "reason": f"Missing or invalid daily OHLC: {', '.join(missing[:3])}{more}."}

    series, directions = _indicator(rule.metric, bars)
    values = series[rule.metric]
    references = series[rule.reference] if rule.reference else None
    current, previous = values[-1], values[-2]
    pivots = []
    if rule.kind == "divergence":
        matched, pivots = _divergence(rule, bars, values, dates)
    elif rule.kind in ("saucer", "twin_peak"):
        matched = _ao_pattern(values, rule.side, rule.kind)
    elif rule.kind == "flip":
        matched = directions[-2] == -rule.side and directions[-1] == rule.side
    elif rule.kind == "band":
        matched = rule.lower <= round(current, 10) < rule.upper
    elif rule.kind == "level":
        difference = float(latest.close) - current if rule.metric == "supertrend" else current
        matched = rule.side * round(difference, 10) > 0
    else:
        # The displayed DI rule always crosses above its named reference.
        side = 1 if rule.metric == "minus_di" else rule.side
        before = previous - references[-2] if references else previous
        after = current - references[-1] if references else current
        matched = side * round(before, 10) <= 0 < side * round(after, 10)

    return {**result, "trend_value": current, "previous_trend_value": previous,
            "trend_reference": references[-1] if references else None, "trend_pivots": pivots,
            "status": "MATCH" if matched else "NO_MATCH"}
