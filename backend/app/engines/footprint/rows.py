"""Price-level (row) bucketing, master prompt sec 8.

Manual/fixed row sizing only -- TradingView's own docs warn that "Auto"
(0.2 x Normalized ATR) sizing drifts over time and is unsuitable for
anything requiring reproducibility (backtesting, scanners). This gives a
simple, deterministic price-tier default; every computed footprint stores
the row_size it actually used, so results stay reproducible even as the
default table is tuned.

Price tiers are a first-pass default, explicitly meant to be validated
against real TradingView footprint output before being treated as final
(master prompt: "validate against real Indian stock price/tick behavior
before finalizing").
"""
from __future__ import annotations

import math

_PRICE_TIERS = [
    (250.0, 0.10),
    (1000.0, 0.50),
    (5000.0, 1.00),
]
_DEFAULT_ROW_SIZE = 5.00  # >= Rs 5000


def default_row_size(price: float) -> float:
    for ceiling, row_size in _PRICE_TIERS:
        if price < ceiling:
            return row_size
    return _DEFAULT_ROW_SIZE


def bucket_price(price: float, row_size: float) -> float:
    """Floors `price` to the row it belongs in."""
    return round(math.floor(price / row_size) * row_size, 4)
