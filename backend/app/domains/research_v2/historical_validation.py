"""Deterministic outcome checks for a released setup plan.

This module never rewrites a signal. It only evaluates candles *after* the
entry candle and reports whether stop or target was reached first.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import Field

from app.domains.research_v2.contracts import CandleState, CanonicalCandle, ContractModel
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
    entry_fill_verified: bool = False
    evaluation_basis: str = "CONDITIONAL_ON_ENTRY_FILL; OHLC_ONLY; COSTS_EXCLUDED"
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
    if direction not in (StrategyDirection.LONG, StrategyDirection.SHORT):
        return HistoricalSetupOutcome(outcome=HistoricalOutcome.NO_PLAN, note="Directional plan required; neutral is not a short trade.")
    if not (stop < entry < target if direction == StrategyDirection.LONG else target < entry < stop):
        return HistoricalSetupOutcome(outcome=HistoricalOutcome.NO_PLAN, note="Stop/entry/target geometry is invalid for this direction.")
    if any(c.state != CandleState.CONFIRMED or c.timeframe != candles[entry_index].timeframe for c in candles):
        return HistoricalSetupOutcome(outcome=HistoricalOutcome.NO_PLAN, note="Outcome checks require confirmed candles of one timeframe.")
    if any(b.start_at < a.end_at for a, b in zip(candles, candles[1:])):
        return HistoricalSetupOutcome(outcome=HistoricalOutcome.NO_PLAN, note="Candle history must be chronological and non-overlapping.")
    for offset, candle in enumerate(candles[entry_index + 1 :], start=1):
        stop_hit = candle.low <= stop if direction == StrategyDirection.LONG else candle.high >= stop
        target_hit = candle.high >= target if direction == StrategyDirection.LONG else candle.low <= target
        if stop_hit and target_hit:
            return HistoricalSetupOutcome(
                outcome=HistoricalOutcome.BOTH_TOUCHED_SAME_CANDLE,
                entry_price=entry, stop_price=stop, target_price=target,
                entry_time=candles[entry_index].end_at, exit_time=candle.end_at,
                bars_elapsed=offset,
                note="Conditional on entry fill: stop and target were both touched; intrabar order is unknown. Exit time is the observation close, not a fill timestamp.",
            )
        if target_hit:
            return HistoricalSetupOutcome(
                outcome=HistoricalOutcome.TARGET_HIT,
                entry_price=entry, stop_price=stop, target_price=target,
                entry_time=candles[entry_index].end_at, exit_time=candle.end_at,
                bars_elapsed=offset, note="Conditional on entry fill: target level reached before stop. Execution price, gaps, costs and exact fill time are not verified.",
            )
        if stop_hit:
            return HistoricalSetupOutcome(
                outcome=HistoricalOutcome.STOP_HIT,
                entry_price=entry, stop_price=stop, target_price=target,
                entry_time=candles[entry_index].end_at, exit_time=candle.end_at,
                bars_elapsed=offset, note="Conditional on entry fill: stop level reached before target. Execution price, gaps, costs and exact fill time are not verified.",
            )
    return HistoricalSetupOutcome(
        outcome=HistoricalOutcome.OPEN,
        entry_price=entry, stop_price=stop, target_price=target,
        entry_time=candles[entry_index].end_at,
        bars_elapsed=max(0, len(candles) - entry_index - 1),
        note="Conditional on entry fill: neither target nor stop was reached in the available history. This is not a completed trade backtest.",
    )
