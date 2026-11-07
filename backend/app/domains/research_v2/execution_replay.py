"""Non-ordering, immutable-plan OHLC replay. Fills and costs are assumptions.

No broker is contacted and no order can be created by this module. Plan release
is an observation timestamp, never backdated to a plotted pivot/signal candle.
"""
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import CandleState, CanonicalCandle, ContractModel, MarketTimeframe
from app.domains.research_v2.strategy_registry import StrategyCandidate, StrategyDirection, StrategyPricePlan


class ReplayState(StrEnum):
    WAITING = "WAITING_FOR_NEXT_BAR"
    OPEN = "OPEN"
    TARGET = "TARGET_REACHED"
    STOP = "STOP_REACHED"
    AMBIGUOUS = "SAME_BAR_AMBIGUOUS"
    CANCELLED = "GAP_INVALIDATED_BEFORE_ENTRY"
    INVALID = "INVALID_HISTORY"


class ReplayAssumptions(ContractModel):
    version: Literal["jovado-execution-replay-1.0.0"] = "jovado-execution-replay-1.0.0"
    entry_model: Literal["NEXT_ELIGIBLE_BAR_OPEN"] = "NEXT_ELIGIBLE_BAR_OPEN"
    slippage_bps: Decimal = Field(default=Decimal("0"), ge=0, le=1000)
    all_in_cost_bps: Decimal | None = Field(default=None, ge=0, le=1000)
    minimum_entry_reward_to_risk: Decimal | None = Field(default=None, gt=0, le=10)
    # None means unknown, not free trading. A supplied rate is an assumed
    # all-in fee on each leg's turnover, not a verified broker tax schedule.


class ReleasedReplayPlan(ContractModel):
    plan_id: str
    symbol: str
    timeframe: MarketTimeframe
    family: str
    direction: StrategyDirection
    released_at: datetime
    signal_confirmed_at: datetime
    anchor_candle_id: str
    snapshot_id: str
    plan: StrategyPricePlan
    report_id: str | None = None
    candidate: StrategyCandidate | None = None
    source_engine_versions: tuple[str, ...] = ()
    assumptions: ReplayAssumptions = Field(default_factory=ReplayAssumptions)
    actual_order_created: Literal[False] = False

    @model_validator(mode="after")
    def geometry(self):
        p = self.plan
        if self.released_at.tzinfo is None or self.signal_confirmed_at.tzinfo is None:
            raise ValueError("Replay timestamps must be timezone-aware")
        if self.released_at < self.signal_confirmed_at:
            raise ValueError("Plan cannot be released before signal confirmation")
        if any(v is None for v in (p.entry_price, p.buffered_stop_price, p.target_price)):
            raise ValueError("Replay requires complete entry/stop/target")
        valid = (p.buffered_stop_price < p.entry_price < p.target_price if self.direction == StrategyDirection.LONG
                 else p.target_price < p.entry_price < p.buffered_stop_price if self.direction == StrategyDirection.SHORT else False)
        if not valid:
            raise ValueError("Replay price geometry must match direction")
        if self.candidate is not None and (
            not self.candidate.entry_ready or self.candidate.plan != p
            or self.candidate.direction != self.direction or self.candidate.family.value != self.family
        ):
            raise ValueError("Saved candidate evidence must match the released plan")
        return self


class ExecutionReplayResult(ContractModel):
    plan_id: str
    state: ReplayState
    model: Literal["HYPOTHETICAL_OHLC_REPLAY"] = "HYPOTHETICAL_OHLC_REPLAY"
    actual_fill_verified: Literal[False] = False
    entry_price: Decimal | None = None
    entry_bar_id: str | None = None
    entry_at: datetime | None = None
    entry_reward_to_risk: Decimal | None = None
    exit_price: Decimal | None = None
    exit_bar_id: str | None = None
    observed_through: datetime | None = None
    gross_per_share: Decimal | None = None
    assumed_cost_per_share: Decimal | None = None
    net_per_share: Decimal | None = None
    assumed_slippage_bps: Decimal
    assumed_all_in_cost_bps: Decimal | None = None
    note: str


def replay_plan(release: ReleasedReplayPlan, candles: tuple[CanonicalCandle, ...]) -> ExecutionReplayResult:
    """Model a market entry at the first eligible *supplied* bar's open.

    A bar that started before release is excluded entirely. Continuity of the
    provider history is not inferred here. The persistence layer requires an
    anchor or accumulated history; gaps/adjustment revisions fail closed there.
    """
    p, assumptions = release.plan, release.assumptions
    base = dict(plan_id=release.plan_id, assumed_slippage_bps=assumptions.slippage_bps,
                assumed_all_in_cost_bps=assumptions.all_in_cost_bps)
    if (any(c.state != CandleState.CONFIRMED or c.timeframe != release.timeframe for c in candles)
            or any(b.start_at < a.end_at for a,b in zip(candles,candles[1:]))):
        return ExecutionReplayResult(**base, state=ReplayState.INVALID, note="Confirmed, ordered, non-overlapping candles of the plan timeframe are required.")
    if release.timeframe in {MarketTimeframe.HOURLY, MarketTimeframe.FIFTEEN_MINUTES} and any(
        a.trading_date == b.trading_date and b.start_at > a.end_at
        for a,b in zip(candles,candles[1:]) if b.start_at >= release.released_at
    ):
        return ExecutionReplayResult(**base, state=ReplayState.INVALID,
            note="Intraday bars are missing within a trading session. Replay withheld instead of skipping an unknown entry/exit window.")
    eligible = tuple(c for c in candles if c.start_at >= release.released_at)
    if not eligible:
        return ExecutionReplayResult(**base, state=ReplayState.WAITING, note="Saved plan: waiting for a complete bar that starts after release. No entry is assumed on a past or partly elapsed bar.")
    long = release.direction == StrategyDirection.LONG
    sign = Decimal(1) if long else Decimal(-1)
    slip = assumptions.slippage_bps / Decimal(10000)
    first = eligible[0]
    entry = first.open * (1 + sign * slip)
    # The saved protective/objective levels cannot bracket this entry anymore.
    if not (p.buffered_stop_price < entry < p.target_price if long else p.target_price < entry < p.buffered_stop_price):
        return ExecutionReplayResult(**base, state=ReplayState.CANCELLED, observed_through=first.end_at,
            note="First eligible open (including assumed slippage) was outside saved stop/target. Simulation cancels entry; it does not manufacture a fill at the old planned price.")
    entry_rr = abs(p.target_price-entry)/abs(entry-p.buffered_stop_price)
    if assumptions.minimum_entry_reward_to_risk is not None and entry_rr < assumptions.minimum_entry_reward_to_risk:
        return ExecutionReplayResult(**base, state=ReplayState.CANCELLED, entry_reward_to_risk=entry_rr,
            observed_through=first.end_at, note="First eligible open no longer meets the frozen minimum entry reward/risk. Conditional simulation cancels before entry; saved levels are unchanged.")
    base.update(entry_price=entry, entry_bar_id=first.candle_id, entry_at=first.start_at, entry_reward_to_risk=entry_rr)
    for index, bar in enumerate(eligible):
        stop = bar.low <= p.buffered_stop_price if long else bar.high >= p.buffered_stop_price
        target = bar.high >= p.target_price if long else bar.low <= p.target_price
        # A later opening gap has a known first observation. Stop-market fills
        # at that adverse open; target-limit fills at its saved limit (no bonus).
        gap_stop = index > 0 and (bar.open <= p.buffered_stop_price if long else bar.open >= p.buffered_stop_price)
        gap_target = index > 0 and (bar.open >= p.target_price if long else bar.open <= p.target_price)
        if stop and target and not gap_stop and not gap_target:
            return ExecutionReplayResult(**base, state=ReplayState.AMBIGUOUS, exit_bar_id=bar.candle_id,
                observed_through=bar.end_at, note="Stop and target are inside the same bar. Ordering and P&L remain unknown; no optimistic intrabar path is invented.")
        if gap_stop or (stop and not gap_target):
            exit_price = (bar.open if gap_stop else p.buffered_stop_price) * (1 - sign * slip)
            state = ReplayState.STOP
        elif target:
            exit_price, state = p.target_price, ReplayState.TARGET
        else:
            continue
        gross = sign * (exit_price - entry)
        cost = ((entry + exit_price) * assumptions.all_in_cost_bps / Decimal(10000)
                if assumptions.all_in_cost_bps is not None else None)
        return ExecutionReplayResult(**base, state=state, exit_price=exit_price, exit_bar_id=bar.candle_id,
            observed_through=bar.end_at, gross_per_share=gross, assumed_cost_per_share=cost,
            net_per_share=gross-cost if cost is not None else None,
            note="Hypothetical next-bar-open entry; gap-aware stop-market / saved target-limit model. Rates are assumptions; actual fills, spread, liquidity and broker charges are not verified. Exit observation time is bar close, not an exact intrabar fill time.")
    return ExecutionReplayResult(**base, state=ReplayState.OPEN, observed_through=eligible[-1].end_at,
        note="Simulated entry is open; no realised P&L. Uses supplied confirmed bars; provider continuity and actual broker fills are not certified.")


def release_identity(*parts: object) -> str:
    return sha256("|".join(map(str,parts)).encode()).hexdigest()


class ExecutionReplayRequest(ContractModel):
    release: ReleasedReplayPlan
    candles: tuple[CanonicalCandle, ...] = Field(max_length=10000)
