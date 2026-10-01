from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.domains.research_v2.contracts import CandleState, CanonicalCandle, MarketTimeframe
from app.domains.research_v2.historical_validation import HistoricalOutcome, evaluate_historical_plan
from app.domains.research_v2.strategy_registry import StrategyDirection, StrategyPricePlan


def candle(index: int, high: str, low: str) -> CanonicalCandle:
    start = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=index)
    return CanonicalCandle(candle_id=f"candle-{index}", timeframe=MarketTimeframe.DAILY, state=CandleState.CONFIRMED, start_at=start, end_at=start + timedelta(days=1), observed_at=start + timedelta(days=1), trading_date=start.date(), open=Decimal("100"), high=Decimal(high), low=Decimal(low), close=Decimal("100"), volume=100, completion_ratio=Decimal("1"))


def plan() -> StrategyPricePlan:
    return StrategyPricePlan(entry_price=Decimal("100"), structural_invalidation_price=Decimal("95"), buffered_stop_price=Decimal("94"), target_price=Decimal("110"), risk_per_share=Decimal("6"), reward_to_risk=Decimal("1.67"))


def test_target_before_stop() -> None:
    result = evaluate_historical_plan(plan=plan(), direction=StrategyDirection.LONG, candles=(candle(0, "102", "99"), candle(1, "111", "98")), entry_index=0)
    assert result.outcome == HistoricalOutcome.TARGET_HIT


def test_same_candle_is_ambiguous() -> None:
    result = evaluate_historical_plan(plan=plan(), direction=StrategyDirection.LONG, candles=(candle(0, "102", "99"), candle(1, "111", "93")), entry_index=0)
    assert result.outcome == HistoricalOutcome.BOTH_TOUCHED_SAME_CANDLE
