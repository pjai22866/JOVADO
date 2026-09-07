"""RSI (Relative Strength Index) — Wilder's smoothing method.

Single source of truth for RSI across the codebase (Smart Engine, Stock
Profile, Scanner). Replaces the Streamlit project's 3 divergent
implementations (scanners.py::rsi/_rsi_series, a local closure in
ui_common.py::render_chart, and one recomputed inline in smart_engine.py) —
all three used a plain rolling mean, not Wilder's smoothing, so none of
them matched TradingView's default RSI.

Wilder's method seeds the average gain/loss as a simple mean of the first
`period` deltas, then smooths every value after that recursively:
    avg[t] = (avg[t-1] * (period - 1) + value[t]) / period
This is NOT the same as pandas' `.ewm(alpha=1/period, adjust=False)`, which
seeds from the very first data point instead of a simple-average window —
that shortcut diverges from true Wilder smoothing during the warmup region.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _wilder_smooth(values: np.ndarray, period: int) -> np.ndarray:
    """values[0] is expected to be NaN (from a preceding .diff()). Returns
    an array the same length as `values`: NaN for the first `period`
    positions, a simple-mean seed at position `period`, and Wilder's
    recursive smoothing for every position after that."""
    n = len(values)
    out = np.full(n, np.nan)
    if n <= period:
        return out

    seed = np.nanmean(values[1:period + 1])
    out[period] = seed
    prev = seed
    for i in range(period + 1, n):
        prev = (prev * (period - 1) + values[i]) / period
        out[i] = prev
    return out


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI for a close-price series. First `period` values are NaN
    (warmup). A flat run (avg_gain == avg_loss == 0) returns 50 rather than
    NaN/inf; an all-gains run (avg_loss == 0, avg_gain > 0) returns 100."""
    delta = close.diff()
    gain = delta.clip(lower=0.0).to_numpy()
    loss = (-delta.clip(upper=0.0)).to_numpy()

    avg_gain = _wilder_smooth(gain, period)
    avg_loss = _wilder_smooth(loss, period)

    with np.errstate(divide="ignore", invalid="ignore"):
        rs = avg_gain / avg_loss
        result = 100 - (100 / (1 + rs))

    result = np.where((avg_loss == 0) & (avg_gain > 0), 100.0, result)
    result = np.where((avg_loss == 0) & (avg_gain == 0), 50.0, result)
    result = np.where(np.isnan(avg_gain) | np.isnan(avg_loss), np.nan, result)

    return pd.Series(result, index=close.index, name=f"rsi_{period}")


def compute(df: pd.DataFrame, period: int = 14, source: str = "close") -> dict[str, pd.Series]:
    """Registry-pattern entry point (matches AlphaLab's indicator framework
    contract): compute(df, **params) -> {column_name: Series}."""
    return {f"rsi_{period}": rsi(df[source], period)}
