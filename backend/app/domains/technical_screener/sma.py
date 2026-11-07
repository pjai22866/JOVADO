"""SMA rules shared by completed daily and hourly candles."""
from math import fsum, isfinite


def valid_close(value):
    if value is None:
        return None
    close = float(value)
    return close if isfinite(close) and close > 0 else None

SMA_PERIODS = (5, 10, 15, 20, 50, 65, 100, 200)
HOURLY_SMA_PERIODS = (10, 20, 50, 100, 200)
PERIODS_BY_TIMEFRAME = {"1D": SMA_PERIODS, "1H": HOURLY_SMA_PERIODS}
SMA_CONDITIONS = (
    ('above', 'Price above SMA'), ('below', 'Price below SMA'),
    ('cross_above', 'Price crosses above SMA'), ('cross_below', 'Price crosses below SMA'),
    ('near_above', 'Price just above SMA'), ('near_below', 'Price just below SMA'),
    ('ma_cross_above', 'Short SMA crosses above long SMA'),
    ('ma_cross_below', 'Short SMA crosses below long SMA'),
)


def validate(condition, period, long_period, proximity_pct, timeframe="1D"):
    periods = PERIODS_BY_TIMEFRAME.get(timeframe)
    if periods is None:
        raise ValueError("Choose Daily or 1H")
    if condition not in dict(SMA_CONDITIONS):
        raise ValueError('Unknown SMA condition')
    if period not in periods or long_period not in periods:
        raise ValueError('Choose an approved SMA period')
    if condition.startswith('ma_') and period >= long_period:
        raise ValueError('Short SMA period must be smaller than long SMA period')
    if not isfinite(proximity_pct) or not 0 < proximity_pct <= 10:
        raise ValueError('Near distance must be greater than 0 and at most 10 percent')


def evaluate_sma(closes, *, condition, period, long_period=200, proximity_pct=1.0, timeframe="1D"):
    validate(condition, period, long_period, proximity_pct, timeframe)
    crossover = 'cross' in condition
    longest = max(period, long_period) if condition.startswith('ma_') else period
    needed = longest + int(crossover)
    if len(closes) < needed:
        unit = 'hourly' if timeframe == '1H' else 'daily'
        return {'status': 'DATA_REQUIRED', 'reason': f'Needs {needed} completed {unit} closes', 'required_bars': needed}
    values = closes[-needed:]
    if any(v is None or not isfinite(float(v)) or float(v) <= 0 for v in values):
        return {'status': 'DATA_REQUIRED', 'reason': 'A required close is missing or invalid', 'required_bars': needed}
    values = [float(v) for v in values]
    sma = fsum(values[-period:]) / period
    lhs, rhs = values[-1], sma
    previous_lhs = previous_rhs = None
    if condition.startswith('ma_'):
        lhs = sma
        rhs = fsum(values[-long_period:]) / long_period
        previous_lhs = fsum(values[-period-1:-1]) / period
        previous_rhs = fsum(values[-long_period-1:-1]) / long_period
    elif crossover:
        previous_lhs = values[-2]
        previous_rhs = fsum(values[-period-1:-1]) / period
    distance = (lhs / rhs - 1) * 100
    matched = compare_values(condition, lhs, rhs, previous_lhs, previous_rhs, proximity_pct)
    return {'status': 'MATCH' if matched else 'NO_MATCH', 'reason': None,
            'close': values[-1], 'lhs': lhs, 'rhs': rhs, 'distance_pct': distance,
            'previous_lhs': previous_lhs, 'previous_rhs': previous_rhs,
            'required_bars': needed}


def compare_values(condition, lhs, rhs, previous_lhs, previous_rhs, proximity_pct):
    if condition == "above":
        return lhs > rhs
    if condition == "below":
        return lhs < rhs
    if condition == "near_above":
        return lhs > rhs and (lhs / rhs - 1) * 100 <= proximity_pct
    if condition == "near_below":
        return lhs < rhs and -(lhs / rhs - 1) * 100 <= proximity_pct
    if condition.endswith("above"):
        return previous_lhs <= previous_rhs and lhs > rhs
    return previous_lhs >= previous_rhs and lhs < rhs
