"""EMA (Exponential Moving Average). Same `.ewm(span=period,
adjust=False).mean()` formula already used throughout the Smart Engine
(MarketRegimeDetector, EMAAlignmentChecker) — single source of truth for
chart overlays too, rather than a fourth divergent implementation."""
from __future__ import annotations

import pandas as pd


def ema(close: pd.Series, period: int) -> pd.Series:
    return close.ewm(span=period, adjust=False).mean().rename(f"ema_{period}")
