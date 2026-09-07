"""Imbalance engine, master prompt sec 10. Exact comparison formula:

    buy_imbalance(N)  := BUY(N)  >= (threshold/100) * SELL(N-1)   (N-1 = one row below)
    sell_imbalance(N) := SELL(N) >= (threshold/100) * BUY(N+1)    (N+1 = one row above)

threshold_pct defaults to 300 (TradingView's own default: one side must be
>= 3x the other), configurable. A level with zero volume on its own side
never counts as imbalanced, even against a zero-volume neighbor (avoids
flagging genuinely empty rows as "imbalanced").

Stacked imbalance: `stacked_min_levels` (default 3) or more CONSECUTIVE
rows each individually satisfying the same-direction imbalance condition.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.engines.footprint.aggregate import LevelResult


@dataclass
class ImbalanceFlags:
    buy_imbalance: bool
    sell_imbalance: bool
    stacked_buy: bool
    stacked_sell: bool


def _stacked_runs(flags: list[bool], min_levels: int) -> list[bool]:
    stacked = [False] * len(flags)
    i = 0
    while i < len(flags):
        if not flags[i]:
            i += 1
            continue
        j = i
        while j < len(flags) and flags[j]:
            j += 1
        if j - i >= min_levels:
            for k in range(i, j):
                stacked[k] = True
        i = j
    return stacked


def compute_imbalances(
    levels: dict[float, LevelResult], threshold_pct: float = 300.0, stacked_min_levels: int = 3
) -> dict[float, ImbalanceFlags]:
    sorted_prices = sorted(levels.keys())
    multiplier = threshold_pct / 100

    buy_flags: list[bool] = []
    sell_flags: list[bool] = []
    for i, price in enumerate(sorted_prices):
        level = levels[price]

        if i > 0:
            below = levels[sorted_prices[i - 1]]
            buy_flags.append(level.buy_volume > 0 and level.buy_volume >= multiplier * below.sell_volume)
        else:
            buy_flags.append(False)

        if i < len(sorted_prices) - 1:
            above = levels[sorted_prices[i + 1]]
            sell_flags.append(level.sell_volume > 0 and level.sell_volume >= multiplier * above.buy_volume)
        else:
            sell_flags.append(False)

    stacked_buy = _stacked_runs(buy_flags, stacked_min_levels)
    stacked_sell = _stacked_runs(sell_flags, stacked_min_levels)

    return {
        price: ImbalanceFlags(
            buy_imbalance=buy_flags[i],
            sell_imbalance=sell_flags[i],
            stacked_buy=stacked_buy[i],
            stacked_sell=stacked_sell[i],
        )
        for i, price in enumerate(sorted_prices)
    }
