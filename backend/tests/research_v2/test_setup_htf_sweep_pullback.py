from decimal import Decimal

from app.domains.research_v2.contracts import MarketTimeframe
from app.domains.research_v2.liquidity import (
    PenetrationClass,
    PoolLifecycle,
    ReclaimKind,
    SweepDirection,
    SweepEvent,
)
from app.domains.research_v2.orchestrator import (
    ResearchOrchestrationRequest,
    build_canonical_research_report,
)
from app.domains.research_v2.setup_htf_sweep_pullback import (
    SetupEntryRoute,
    SetupGateDisposition,
    TradeSetupState,
    analyze_htf_sweep_pullback_setup,
)
from app.domains.research_v2.support_resistance import (
    LevelHierarchy,
    LevelLifecycle,
)
from tests.research_v2.test_orchestrator import canonical_snapshot


def _entry_ready_inputs(*, add_confirmation: bool):
    snapshot = canonical_snapshot()
    report = build_canonical_research_report(ResearchOrchestrationRequest(snapshot=snapshot))
    hourly_frame = next(item for item in snapshot.timeframes if item.timeframe == MarketTimeframe.HOURLY)
    fifteen_frame = next(
        item for item in snapshot.timeframes if item.timeframe == MarketTimeframe.FIFTEEN_MINUTES
    )
    trigger_index = len(hourly_frame.confirmed_candles) - 3
    trigger = hourly_frame.confirmed_candles[trigger_index]
    boundary = trigger.close

    base_support = report.reports.support_resistance.timeframes[0].zones[0]
    base_resistance = report.reports.support_resistance.timeframes[0].zones[1]
    support = base_support.model_copy(
        update={
            "lower": boundary - Decimal("0.50"),
            "upper": boundary + Decimal("0.50"),
            "center": boundary,
            "hierarchy": LevelHierarchy.HTF_MAJOR,
            "lifecycle": LevelLifecycle.ESTABLISHED,
            "invalidation_close": boundary - Decimal("1.20"),
            "distance_from_spot_pct": Decimal("0"),
        }
    )

    eligible = next(item for item in fifteen_frame.confirmed_candles if item.end_at > trigger.end_at)
    entry_price = boundary + Decimal("0.10")
    resistance = base_resistance.model_copy(
        update={
            "lower": entry_price + Decimal("10"),
            "upper": entry_price + Decimal("10.50"),
            "center": entry_price + Decimal("10.25"),
            "hierarchy": LevelHierarchy.HTF_MAJOR,
            "lifecycle": LevelLifecycle.FRESH,
            "distance_from_spot_pct": Decimal("8"),
        }
    )
    level_frames = tuple(
        item.model_copy(update={"zones": (support, resistance) if item.timeframe == MarketTimeframe.MONTHLY else ()})
        for item in report.reports.support_resistance.timeframes
    )
    levels = report.reports.support_resistance.model_copy(
        update={
            "spot": boundary,
            "spot_timeframe": MarketTimeframe.FIFTEEN_MINUTES,
            "timeframes": level_frames,
        }
    )

    event = SweepEvent(
        event_id="a" * 64,
        pool_id="b" * 64,
        timeframe=MarketTimeframe.HOURLY,
        direction=SweepDirection.BULLISH,
        lifecycle=PoolLifecycle.RECLAIMED,
        sweep_candle_id=trigger.candle_id,
        swept_at=trigger.end_at,
        sweep_index=trigger_index,
        swept_boundary=boundary,
        sweep_extreme=boundary - Decimal("1"),
        penetration_atr=Decimal("0.50"),
        penetration_class=PenetrationClass.CONTROLLED,
        reclaim_kind=ReclaimKind.SAME_CANDLE,
        reclaim_candle_id=trigger.candle_id,
        reclaimed_at=trigger.end_at,
        reclaim_index=trigger_index,
        reclaim_close=trigger.close,
        required_reclaim_close=boundary,
        reclaim_delay_bars=0,
        close_location_ratio=Decimal("0.75"),
        body_atr=Decimal("0.50"),
        wick_atr=Decimal("0.50"),
        volume_ratio=Decimal("1.20"),
        invalidation_close=boundary - Decimal("1"),
        context_zone_ids=(support.zone_id,),
        context_timeframes=(MarketTimeframe.MONTHLY,),
    )
    liquidity_frames = tuple(
        item.model_copy(update={"latest_bullish_sweep": event})
        if item.timeframe == MarketTimeframe.HOURLY
        else item
        for item in report.reports.liquidity.timeframes
    )
    liquidity = report.reports.liquidity.model_copy(update={"timeframes": liquidity_frames})

    if add_confirmation:
        confirmed = eligible.model_copy(
            update={
                "open": boundary,
                "low": boundary - Decimal("0.05"),
                "high": boundary + Decimal("0.20"),
                "close": entry_price,
            }
        )
        fifteen_candles = tuple(
            confirmed if item.candle_id == eligible.candle_id else item
            for item in fifteen_frame.confirmed_candles
        )
        updated_fifteen = fifteen_frame.model_copy(update={"confirmed_candles": fifteen_candles})
        snapshot_frames = tuple(
            updated_fifteen if item.timeframe == MarketTimeframe.FIFTEEN_MINUTES else item
            for item in snapshot.timeframes
        )
        snapshot = snapshot.model_copy(update={"timeframes": snapshot_frames})

    return {
        "snapshot": snapshot,
        "trend": report.reports.trend,
        "levels": levels,
        "liquidity": liquidity,
        "volatility": report.reports.volatility_risk,
        "context": report.reports.multi_timeframe_context,
    }


def test_setup_releases_retest_entry_only_after_every_required_gate_passes() -> None:
    setup = analyze_htf_sweep_pullback_setup(**_entry_ready_inputs(add_confirmation=True))

    assert setup.state == TradeSetupState.ENTRY_READY
    assert setup.entry_ready is True
    assert setup.entry.route == SetupEntryRoute.RETEST
    assert setup.entry.reward_to_risk is not None
    assert setup.entry.reward_to_risk >= Decimal("2")
    assert setup.entry.buffered_stop_price < setup.entry.structural_invalidation_price
    assert all(
        gate.disposition == SetupGateDisposition.PASS
        for gate in setup.gates
        if gate.name.value != "EVENT_RISK"
    )
    assert "score" not in setup.model_dump()
    assert setup.trade_authorization is False


def test_setup_expires_after_two_hourly_bars_without_a_15m_confirmation() -> None:
    setup = analyze_htf_sweep_pullback_setup(**_entry_ready_inputs(add_confirmation=False))

    assert setup.state == TradeSetupState.EXPIRED
    assert setup.entry_ready is False
    assert setup.entry.route == SetupEntryRoute.NONE
    assert any("expired" in blocker.lower() for blocker in setup.blockers)
