"""On-Balance Volume — single source of truth, same consolidation pattern
as rsi.py (D026-D028 style: one hand-rolled implementation, every
consumer calls it instead of recomputing).

Before this consolidation, OBV was computed independently in 4 places
across Quantora (legacy_verdict.py, InstitutionalScore, OBVDivergence-
Detector, all_index.py) plus 2 more in the old Streamlit dashboard.
Verified all of them are the same underlying indicator (cumulative
signed volume) differing only in an index-0 seeding convention that no
consumer's actual .tail()/.iloc[-N] window ever touches in practice —
each consumer keeps its own interpretation/threshold logic on top of
this one shared series, exactly like RSI.

Seeded at 0 (not NaN) at index 0 — matches the majority convention
(3 of the original 6 implementations already seeded this way).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def obv(df: pd.DataFrame) -> pd.Series:
    """Cumulative signed volume: +volume on an up close, -volume on a
    down close, unchanged on a flat close. Vectorized equivalent of the
    loop-based formula, with the first value forced to 0 (the vectorized
    `sign(diff())` form would otherwise leave it NaN, since diff() has
    nothing to compare the first row against)."""
    sign = np.sign(df["close"].diff())
    sign.iloc[0] = 0
    return (sign * df["volume"]).cumsum().rename("obv")
