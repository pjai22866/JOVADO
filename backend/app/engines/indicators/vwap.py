"""Rolling VWAP (20-period) — volume-weighted typical price over a
trailing window. Distinct from AnchoredVWAP in the Smart Engine (which
anchors to a detected swing point for signal logic); this is the plain
moving overlay a price-chart toggle needs, with no anchor point implied
by the frontend."""
from __future__ import annotations

import pandas as pd


def rolling_vwap(df: pd.DataFrame, period: int = 20) -> pd.Series:
    typical = (df["high"] + df["low"] + df["close"]) / 3
    tpv = typical * df["volume"]
    vwap = tpv.rolling(period).sum() / df["volume"].rolling(period).sum()
    return vwap.rename("vwap")
