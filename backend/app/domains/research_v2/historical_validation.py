"""Deterministic outcome checks for a released setup plan.

This module never rewrites a signal. It only evaluates candles *after* the
entry candle and reports whether stop or target was reached first.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import Field

from app.domains.research_v2.contracts import CanonicalCandle, ContractModel
from app.domains.research_v2.strategy_registry import StrategyDirection, StrategyPricePlan


class HistoricalOutcome(StrEnum):
    TARGET_HIT = "TARGET_HIT"
    STOP_HIT = "STOP_HIT"
    BOTH_TOUCHED_SAME_CANDLE = "BOTH_TOUCHED_SAME_CANDLE"
    OPEN = "OPEN"
    NO_PLAN = "NO_PLAN"


class HistoricalSetupOutcome(ContractModel):
    outcome: HistoricalOutcome
    entry_price: Decimal | None = None
    stop_price: Decimal | None = None
    target_price: Decimal | None = None
    entry_time: datetime | None = None
    exit_time: datetime | None = None
    bars_elapsed: int = Field(default=0, ge=0)
    note: str


def evaluate_historical_plan(
    *,
    plan: StrategyPricePlan,
    direction: StrategyDirection,
    candles: tuple[CanonicalCandle, ...],
    entry_index: int,
) -> HistoricalSetupOutcome:
    """Evaluate a plan against candles strictly after its entry candle.

    A candle that touches both stop and target is intentionally ambiguous;
    without intrabar data it is not safe to assume which one came first.
    """
    if any(value is None for value in (plan.entry_price, plan.buffered_stop_price, plan.target_price)):
        return HistoricalSetupOutcome(outcome=HistoricalOutcome.NO_PLAN, note="No complete released plan to validate.")
    if entry_index < 0 or entry_index >= len(candles):
        return HistoricalSetupOutcome(outcome=HistoricalOutcome.NO_PLAN, note="Entry candle index is outside the available history.")
    entry = plan.entry_price
    stop = plan.buffered_stop_price
    target = plan.target_price
    assert entry is not None and stop is not None and target is not None
    for offset, candle in enumerate(candles[entry_index + 1 :], start=1):
        stop_hit = candle.low <= stop if direction == StrategyDirection.LONG else candle.high >= stop
        target_hit = candle.high >= target if direction == StrategyDirection.LONG else candle.low <= target
        if stop_hit and target_hit:
            return HistoricalSetupOutcome(
                outcome=HistoricalOutcome.BOTH_TOUCHED_SAME_CANDLE,
                entry_price=entry, stop_price=stop, target_price=target,
                entry_time=candles[entry_index].start_at, exit_time=candle.start_at,
                bars_elapsed=offset,
                note="Stop and target were both touched; intrabar order is unknown.",
            )
        if target_hit:
            return HistoricalSetupOutcome(
                outcome=HistoricalOutcome.TARGET_HIT,
                entry_price=entry, stop_price=stop, target_price=target,
                entry_time=candles[entry_index].start_at, exit_time=candle.start_at,
                bars_elapsed=offset, note="Target was reached before the stop.",
            )
        if stop_hit:
            return HistoricalSetupOutcome(
                outcome=HistoricalOutcome.STOP_HIT,
                entry_price=entry, stop_price=stop, target_price=target,
                entry_time=candles[entry_index].start_at, exit_time=candle.start_at,
                bars_elapsed=offset, note="Stop was reached before the target.",
            )
    return HistoricalSetupOutcome(
        outcome=HistoricalOutcome.OPEN,
        entry_price=entry, stop_price=stop, target_price=target,
        entry_time=candles[entry_index].start_at,
        bars_elapsed=max(0, len(candles) - entry_index - 1),
        note="Neither target nor stop was reached in the available history.",
    )
