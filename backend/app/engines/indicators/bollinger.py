"""Bollinger Bands (20, 2) — simple moving average +/- 2 standard
deviations, the standard default period/multiplier."""
from __future__ import annotations

import pandas as pd


def bollinger_bands(close: pd.Series, period: int = 20, mult: float = 2.0) -> dict[str, pd.Series]:
    mid = close.rolling(period).mean()
    std = close.rolling(period).std()
    return {
        "bb_mid": mid.rename("bb_mid"),
        "bb_upper": (mid + mult * std).rename("bb_upper"),
        "bb_lower": (mid - mult * std).rename("bb_lower"),
    }
