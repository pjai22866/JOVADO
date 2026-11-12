from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from app.domains.research_v2.contracts import CanonicalCandle


def rounded(value: float, places: str = "0.0001") -> Decimal:
    return Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def true_ranges(candles: tuple[CanonicalCandle, ...]) -> list[float]:
    if not candles:
        return []
    result = [float(candles[0].high - candles[0].low)]
    for previous, current in zip(candles, candles[1:]):
        high = float(current.high)
        low = float(current.low)
        previous_close = float(previous.close)
        result.append(max(high - low, abs(high - previous_close), abs(low - previous_close)))
    return result


def wilder_average(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    current = sum(values[:period]) / period
    result[period - 1] = current
    for index in range(period, len(values)):
        current = ((current * (period - 1)) + values[index]) / period
        result[index] = current
    return result


def seeded_ema(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    seed = sum(values[:period]) / period
    result[period - 1] = seed
    alpha = 2.0 / (period + 1.0)
    current = seed
    for index in range(period, len(values)):
        current = (values[index] * alpha) + (current * (1.0 - alpha))
        result[index] = current
    return result


def wilder_dmi(candles, period: int) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """Return aligned ADX, +DI and -DI series with Wilder's initial averages."""
    true_ranges: list[float] = []
    plus_moves: list[float] = []
    minus_moves: list[float] = []
    for previous, current in zip(candles, candles[1:]):
        current_high = float(current.high)
        current_low = float(current.low)
        previous_high = float(previous.high)
        previous_low = float(previous.low)
        previous_close = float(previous.close)
        upward = current_high - previous_high
        downward = previous_low - current_low
        plus_moves.append(upward if upward > downward and upward > 0 else 0.0)
        minus_moves.append(downward if downward > upward and downward > 0 else 0.0)
        true_ranges.append(
            max(
                current_high - current_low,
                abs(current_high - previous_close),
                abs(current_low - previous_close),
            )
        )

    plus_di = [None] * len(candles)
    minus_di = [None] * len(candles)
    adx = [None] * len(candles)
    if len(true_ranges) < period:
        return adx, plus_di, minus_di

    smoothed_tr = sum(true_ranges[:period])
    smoothed_plus = sum(plus_moves[:period])
    smoothed_minus = sum(minus_moves[:period])
    dx_values: list[float] = []

    for index in range(period - 1, len(true_ranges)):
        if index >= period:
            smoothed_tr = smoothed_tr - (smoothed_tr / period) + true_ranges[index]
            smoothed_plus = smoothed_plus - (smoothed_plus / period) + plus_moves[index]
            smoothed_minus = smoothed_minus - (smoothed_minus / period) + minus_moves[index]
        if smoothed_tr <= 0:
            latest_plus_di = latest_minus_di = 0.0
        else:
            latest_plus_di = 100.0 * smoothed_plus / smoothed_tr
            latest_minus_di = 100.0 * smoothed_minus / smoothed_tr
        plus_di[index + 1] = latest_plus_di
        minus_di[index + 1] = latest_minus_di
        denominator = latest_plus_di + latest_minus_di
        dx_values.append(
            0.0
            if denominator == 0
            else 100.0 * abs(latest_plus_di - latest_minus_di) / denominator
        )

    adx[period:] = wilder_average(dx_values, period)
    return adx, plus_di, minus_di


def wilder_rsi(closes: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return result
    changes = [current - previous for previous, current in zip(closes, closes[1:])]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    average_gain = sum(gains[:period]) / period
    average_loss = sum(losses[:period]) / period

    def value() -> float:
        if average_gain == 0 and average_loss == 0:
            return 50.0
        if average_loss == 0:
            return 100.0
        relative_strength = average_gain / average_loss
        return 100.0 - (100.0 / (1.0 + relative_strength))

    result[period] = value()
    for change_index in range(period, len(changes)):
        average_gain = ((average_gain * (period - 1)) + gains[change_index]) / period
        average_loss = ((average_loss * (period - 1)) + losses[change_index]) / period
        result[change_index + 1] = value()
    return result


def efficiency_ratio(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    total_variation = sum(abs(current - previous) for previous, current in zip(values, values[1:]))
    if total_variation == 0:
        return 0.0
    return abs(values[-1] - values[0]) / total_variation



def chaikin_money_flow(highs: list[float], lows: list[float], closes: list[float], volumes: list[float], period: int) -> float | None:
    if len(volumes) < period:
        return None
    flow = []
    for high, low, close, volume in zip(highs[-period:], lows[-period:], closes[-period:], volumes[-period:]):
        multiplier = 0.0 if high == low else ((close - low) - (high - close)) / (high - low)
        flow.append(multiplier * volume)
    total_volume = sum(volumes[-period:])
    return None if total_volume <= 0 else sum(flow) / total_volume
