"""Tests for the single-source-of-truth RSI implementation.

`test_matches_naive_reference` cross-checks the vectorized implementation
against an intentionally simple, unoptimized loop that encodes Wilder's
formula directly — a different code path computing the same thing, to catch
implementation bugs in the vectorized version. This confirms internal
correctness (the code faithfully implements Wilder's documented algorithm,
which is what TradingView's default RSI uses); it is not a substitute for
comparing against a captured real TradingView value, which should be added
once real reference data is available (mirrors AlphaLab's D028 discipline).
"""
import numpy as np
import pandas as pd
import pytest

from app.engines.indicators.rsi import rsi


def naive_wilder_rsi(closes: list[float], period: int = 14) -> list[float]:
    """Deliberately simple, unvectorized reference implementation."""
    out = [float("nan")] * len(closes)
    gains, losses = [], []
    for i in range(1, len(closes)):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))

    if len(gains) < period:
        return out

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    out[period] = _rsi_value(avg_gain, avg_loss)

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        out[i + 1] = _rsi_value(avg_gain, avg_loss)

    return out


def _rsi_value(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0 and avg_gain == 0:
        return 50.0
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


@pytest.fixture
def rng() -> np.random.Generator:
    return np.random.default_rng(42)


def test_matches_naive_reference(rng):
    closes = list(100 + np.cumsum(rng.normal(0, 1, size=200)))
    expected = naive_wilder_rsi(closes, period=14)
    actual = rsi(pd.Series(closes), period=14).tolist()

    assert len(actual) == len(expected)
    for exp, act in zip(expected, actual):
        if np.isnan(exp):
            assert np.isnan(act)
        else:
            assert act == pytest.approx(exp, abs=1e-9)


def test_warmup_is_nan():
    closes = pd.Series(range(1, 21))  # 20 bars, period 14
    result = rsi(closes, period=14)
    assert result.iloc[:14].isna().all()
    assert not pd.isna(result.iloc[14])


def test_monotonic_up_is_100():
    closes = pd.Series(range(1, 31))
    result = rsi(closes, period=14)
    assert (result.iloc[14:] == 100.0).all()


def test_monotonic_down_is_0():
    closes = pd.Series(range(30, 0, -1))
    result = rsi(closes, period=14)
    assert (result.iloc[14:] == 0.0).all()


def test_flat_series_is_50():
    closes = pd.Series([100.0] * 30)
    result = rsi(closes, period=14)
    assert (result.iloc[14:] == 50.0).all()


def test_too_short_series_is_all_nan():
    closes = pd.Series(range(1, 10))  # only 9 bars, period 14
    result = rsi(closes, period=14)
    assert result.isna().all()
