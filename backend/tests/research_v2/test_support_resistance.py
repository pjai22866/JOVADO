from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domains.research_v2.contracts import (
    DataStatus,
    MarketTimeframe,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.domains.research_v2.market_structure import analyze_market_structure
from app.domains.research_v2.support_resistance import (
    DEFAULT_SUPPORT_RESISTANCE_CONFIG,
    LevelHierarchy,
    LevelLifecycle,
    LevelRole,
    LevelSourceKind,
    LiveLevelState,
    ReactionKind,
    _atr_series,
    _candidates,
    _cluster_candidates,
    _reactions,
    _weakening,
    analyze_support_resistance,
)
from app.main import app
from tests.research_v2.helpers import AS_OF, INSTRUMENT, frame, snapshot


BULLISH = [
    100, 102, 105, 103, 101, 104, 108, 106, 104, 108, 112,
    109, 107, 111, 116, 113, 110, 115, 120, 117, 114, 119,
    124, 121, 118, 123, 128, 125, 122, 127, 132, 129, 126,
]


def test_every_timeframe_has_its_own_level_sources_and_zone_ids() -> None:
    report = analyze_support_resistance(snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER}))

    assert report.status == "COMPLETE"
    assert tuple(item.timeframe for item in report.timeframes) == TIMEFRAME_ORDER
    ids: set[str] = set()
    for item in report.timeframes:
        assert item.status == "READY"
        assert item.zones
        for zone in item.zones:
            assert zone.timeframe == item.timeframe
            assert zone.zone_id not in ids
            ids.add(zone.zone_id)
            assert all(source.timeframe == item.timeframe for source in zone.sources)


def test_external_monthly_weekly_daily_swings_are_htf_major() -> None:
    report = analyze_support_resistance(snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER}))

    for timeframe in (MarketTimeframe.MONTHLY, MarketTimeframe.WEEKLY, MarketTimeframe.DAILY):
        item = next(group for group in report.timeframes if group.timeframe == timeframe)
        external_zones = [
            zone
            for zone in item.zones
            if any(source.kind == LevelSourceKind.EXTERNAL_SWING for source in zone.sources)
        ]
        assert external_zones
        assert all(zone.hierarchy == LevelHierarchy.HTF_MAJOR for zone in external_zones)


def test_hourly_and_fifteen_minute_external_swings_stay_timeframe_major() -> None:
    report = analyze_support_resistance(snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER}))

    for timeframe in (MarketTimeframe.HOURLY, MarketTimeframe.FIFTEEN_MINUTES):
        item = next(group for group in report.timeframes if group.timeframe == timeframe)
        external_zones = [
            zone
            for zone in item.zones
            if any(source.kind == LevelSourceKind.EXTERNAL_SWING for source in zone.sources)
        ]
        assert external_zones
        assert all(zone.hierarchy == LevelHierarchy.TIMEFRAME_MAJOR for zone in external_zones)


def test_matching_prices_form_auditable_cross_timeframe_confluence() -> None:
    report = analyze_support_resistance(snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER}))

    assert report.confluences
    confluence = max(report.confluences, key=lambda item: len(item.timeframes))
    assert confluence.timeframes == TIMEFRAME_ORDER
    assert len(confluence.member_zone_ids) == 5
    linked = [
        zone
        for item in report.timeframes
        for zone in item.zones
        if zone.confluence_group_id == confluence.confluence_id
    ]
    assert len(linked) == 5
    assert all(zone.confluence_timeframes == TIMEFRAME_ORDER for zone in linked)


def test_swing_zones_follow_source_candle_geometry_and_never_mix_highs_lows() -> None:
    canonical = snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER})
    structure = analyze_market_structure(canonical)
    daily = next(item for item in canonical.timeframes if item.timeframe == MarketTimeframe.DAILY)
    daily_structure = next(item for item in structure.timeframes if item.timeframe == MarketTimeframe.DAILY)
    candidates = _candidates(daily, daily_structure, _atr_series(daily, 14), DEFAULT_SUPPORT_RESISTANCE_CONFIG)

    for candidate in candidates:
        candle = daily.confirmed_candles[candidate.evidence.origin_index]
        if candidate.evidence.swing_kind == "LOW":
            assert candidate.seed_lower == float(candle.low)
            assert candidate.seed_upper == min(float(candle.open), float(candle.close))
        else:
            assert candidate.seed_lower == max(float(candle.open), float(candle.close))
            assert candidate.seed_upper == float(candle.high)
    assert all(
        len({candidate.evidence.swing_kind for candidate in group}) == 1
        for group in _cluster_candidates(candidates, DEFAULT_SUPPORT_RESISTANCE_CONFIG)
    )

    report = analyze_support_resistance(canonical, structure=structure)
    for item in report.timeframes:
        for zone in item.zones:
            assert len({source.swing_kind for source in zone.sources}) == 1
            for source in (entry for entry in zone.sources if entry.kind in {LevelSourceKind.PRIOR_PERIOD_HIGH, LevelSourceKind.PRIOR_PERIOD_LOW}):
                frame_for_source = next(frame for frame in canonical.timeframes if frame.timeframe == source.timeframe)
                assert source.origin_candle_id == frame_for_source.confirmed_candles[-2].candle_id


def test_each_timeframe_exposes_near_execution_and_next_major_references() -> None:
    report = analyze_support_resistance(snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER}))

    for item in report.timeframes:
        selected = item.selected
        assert selected.nearest_support is not None
        assert selected.nearest_resistance is not None
        assert selected.nearest_support.timeframe == item.timeframe
        assert selected.nearest_resistance.timeframe == item.timeframe
        if selected.next_major_support is not None:
            assert selected.next_major_support.hierarchy != LevelHierarchy.TACTICAL
        if selected.next_major_resistance is not None:
            assert selected.next_major_resistance.hierarchy != LevelHierarchy.TACTICAL


def test_consecutive_candles_inside_zone_count_as_one_reaction_episode() -> None:
    test_frame = frame(
        MarketTimeframe.DAILY,
        [105, 100, 100.4, 103, 105, 106, 107, 108, 100.2, 103.2, 105, 106, 107, 108, 109],
        half_range=0.4,
    )
    reactions = _reactions(
        "a" * 64,
        test_frame,
        99.5,
        100.5,
        LevelRole.SUPPORT,
        0,
        [2.0] * 15,
        DEFAULT_SUPPORT_RESISTANCE_CONFIG,
    )

    assert len(reactions) == 2
    assert reactions[0].entry_index == 1
    assert reactions[1].entry_index == 8
    assert reactions[0].entered_at < reactions[1].entered_at


def test_wick_through_buffer_is_reclaim_evidence_not_failed_close() -> None:
    base = frame(MarketTimeframe.HOURLY, [105, 100, 103, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116], half_range=0.4)
    candles = list(base.confirmed_candles)
    candles[1] = candles[1].model_copy(
        update={"open": Decimal("100.2"), "high": Decimal("101"), "low": Decimal("98.5"), "close": Decimal("100")}
    )
    custom = base.model_copy(update={"confirmed_candles": tuple(candles)})

    reactions = _reactions(
        "b" * 64,
        custom,
        99.5,
        100.5,
        LevelRole.SUPPORT,
        0,
        [2.0] * 15,
        DEFAULT_SUPPORT_RESISTANCE_CONFIG,
    )

    assert reactions[0].kind == ReactionKind.WICK_SWEEP_RECLAIM
    assert reactions[0].wick_crossed_invalidation
    assert not reactions[0].close_crossed_invalidation


def test_close_beyond_buffer_is_failed_reaction() -> None:
    base = frame(MarketTimeframe.HOURLY, [105, 98, 96, 95, 94, 93, 92, 91, 90, 89, 88, 87, 86, 85, 84], half_range=0.4)
    candles = list(base.confirmed_candles)
    candles[1] = candles[1].model_copy(
        update={"open": Decimal("99.8"), "high": Decimal("100"), "low": Decimal("97.6"), "close": Decimal("98")}
    )
    base = base.model_copy(update={"confirmed_candles": tuple(candles)})
    reactions = _reactions(
        "c" * 64,
        base,
        99.5,
        100.5,
        LevelRole.SUPPORT,
        0,
        [2.0] * 15,
        DEFAULT_SUPPORT_RESISTANCE_CONFIG,
    )

    assert reactions[0].kind == ReactionKind.FAILED_REACTION
    assert reactions[0].close_crossed_invalidation


def test_nearest_and_structurally_strongest_are_selected_independently() -> None:
    scales = {
        MarketTimeframe.MONTHLY: 0.80,
        MarketTimeframe.WEEKLY: 0.85,
        MarketTimeframe.DAILY: 0.90,
        MarketTimeframe.HOURLY: 0.95,
        MarketTimeframe.FIFTEEN_MINUTES: 1.00,
    }
    report = analyze_support_resistance(
        snapshot({tf: [value * scales[tf] for value in BULLISH] for tf in TIMEFRAME_ORDER})
    )

    assert report.selected.nearest_support is not None
    assert report.selected.strongest_support is not None
    assert report.selected.nearest_support.timeframe == MarketTimeframe.FIFTEEN_MINUTES
    assert report.selected.strongest_support.hierarchy == LevelHierarchy.HTF_MAJOR
    assert report.selected.nearest_support.zone_id != report.selected.strongest_support.zone_id


def test_role_flip_requires_a_close_beyond_the_wide_zone_then_a_retest() -> None:
    report = analyze_support_resistance(snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER}))
    daily = next(item for item in report.timeframes if item.timeframe == MarketTimeframe.DAILY)

    pending = next(zone for zone in daily.zones if zone.center == Decimal("125.0000"))
    # Two distinct source zones share this center; select the later geometry,
    # rather than relying on hash-dependent display ordering.
    flipped = next(zone for zone in daily.zones if zone.lower == Decimal("113.0000") and zone.upper == Decimal("114.0000"))
    assert pending.origin_role == LevelRole.RESISTANCE
    assert pending.current_role == LevelRole.SUPPORT
    assert pending.breaks
    # Its breakout was confirmed, but the structural role flip still needs an
    # opposite-side retest; source-candle zone geometry does not waive that rule.
    assert pending.lifecycle == LevelLifecycle.ROLE_FLIP_PENDING
    # A newly merged zone version is born only when its latest source confirms.
    # It cannot inherit retests against geometry that was not available then.
    assert flipped.confirmed_at == max(source.confirmed_at for source in flipped.sources)
    assert all(reaction.entered_at > flipped.confirmed_at for reaction in flipped.reactions)
    assert flipped.lifecycle == LevelLifecycle.FRESH


def test_weakening_evidence_uses_reaction_contraction_and_zone_residence() -> None:
    test_frame = frame(
        MarketTimeframe.DAILY,
        [105, 100, 104, 106, 100, 103, 105, 100, 102, 104, 100, 100.1, 100.2, 100.1, 100.2],
        half_range=0.4,
    )
    reactions = _reactions(
        "d" * 64,
        test_frame,
        99.5,
        100.5,
        LevelRole.SUPPORT,
        0,
        [2.0] * 15,
        DEFAULT_SUPPORT_RESISTANCE_CONFIG,
    )
    evidence = _weakening(
        reactions,
        test_frame,
        99.5,
        100.5,
        DEFAULT_SUPPORT_RESISTANCE_CONFIG,
    )

    assert "repeated_recent_closes_inside_zone" in evidence


def test_developing_candle_changes_only_live_probe_not_confirmed_evidence() -> None:
    confirmed_snapshot = snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER})
    frames = list(confirmed_snapshot.timeframes)
    frames[-1] = frame(MarketTimeframe.FIFTEEN_MINUTES, BULLISH, developing_close=140)
    live_snapshot = confirmed_snapshot.model_copy(update={"timeframes": tuple(frames)})

    confirmed = analyze_support_resistance(confirmed_snapshot)
    live = analyze_support_resistance(live_snapshot)
    confirmed_map, live_map = confirmed.timeframes[-1], live.timeframes[-1]

    assert len(confirmed_map.zones) == len(live_map.zones)
    for before, after in zip(confirmed_map.zones, live_map.zones):
        assert before.zone_id == after.zone_id
        assert before.sources == after.sources
        assert before.reactions == after.reactions
        assert before.breaks == after.breaks
        assert after.live_probe is not None
        assert not after.live_probe.decision_eligible


def test_live_close_outside_buffer_is_pending_not_confirmed_break() -> None:
    frames = {tf: BULLISH for tf in TIMEFRAME_ORDER}
    canonical = snapshot(frames)
    changed = list(canonical.timeframes)
    changed[-1] = frame(MarketTimeframe.FIFTEEN_MINUTES, BULLISH, developing_close=150)
    report = analyze_support_resistance(canonical.model_copy(update={"timeframes": tuple(changed)}))
    fifteen = report.timeframes[-1]

    pending = [zone for zone in fifteen.zones if zone.live_probe and zone.live_probe.state == LiveLevelState.PENDING_CLOSE_BREAK]
    assert pending
    assert all(zone.lifecycle in {LevelLifecycle.BREAK_PENDING, LevelLifecycle.BROKEN, LevelLifecycle.ROLE_FLIP_PENDING, LevelLifecycle.RETIRED, LevelLifecycle.FLIPPED_SUPPORT, LevelLifecycle.FLIPPED_RESISTANCE} for zone in pending)
    assert all(zone.lifecycle != LevelLifecycle.BREAK_PENDING for zone in pending if zone.breaks)
    assert all(not zone.live_probe.decision_eligible for zone in pending)


def test_new_listing_uses_only_available_prior_period_references_without_inventing_swings() -> None:
    values = [100 + index * 0.2 for index in range(15)]
    report = analyze_support_resistance(snapshot({tf: values for tf in TIMEFRAME_ORDER}))

    assert report.status == "COMPLETE"
    assert all(item.status == "READY" for item in report.timeframes)
    assert all(not item.zones for item in report.timeframes[-2:])
    for item in report.timeframes[:3]:
        assert item.zones
        assert all(
            source.kind in {LevelSourceKind.PRIOR_PERIOD_HIGH, LevelSourceKind.PRIOR_PERIOD_LOW}
            for zone in item.zones
            for source in zone.sources
        )


def test_structure_report_from_another_snapshot_is_rejected() -> None:
    first = snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER})
    second_values = [value + 10 for value in BULLISH]
    second = snapshot({tf: second_values for tf in TIMEFRAME_ORDER})

    with pytest.raises(ValueError, match="must belong"):
        analyze_support_resistance(first, structure=analyze_market_structure(second))


def test_fully_unavailable_snapshot_returns_explicit_unavailable_report() -> None:
    canonical = build_canonical_snapshot(
        instrument=INSTRUMENT,
        as_of=AS_OF,
        exchange_session_date=AS_OF.date(),
        timeframes=tuple(
            TimeframeSnapshot(
                timeframe=timeframe,
                status=DataStatus.UNAVAILABLE,
                reason="fixture unavailable",
            )
            for timeframe in TIMEFRAME_ORDER
        ),
    )

    report = analyze_support_resistance(canonical)

    assert report.status == "UNAVAILABLE"
    assert report.spot is None
    assert report.spot_timeframe is None
    assert all(item.status == DataStatus.UNAVAILABLE for item in report.timeframes)


def test_api_is_deterministic_and_contains_no_score_or_confidence() -> None:
    canonical = snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER})
    first = analyze_support_resistance(canonical)
    second = analyze_support_resistance(canonical)
    response = TestClient(app).post(
        "/api/v1/research-v2/support-resistance",
        json=canonical.model_dump(mode="json"),
    )

    assert first == second
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-support-resistance-3.3.0"
    assert payload["report_id"] == first.report_id
    assert all("selected" in item for item in payload["timeframes"])
    serialized = str(payload).lower()
    assert "score" not in serialized
    assert "confidence" not in serialized


def test_clean_room_module_does_not_import_legacy_level_engines() -> None:
    source = (
        Path(__file__).parents[2] / "app/domains/research_v2/support_resistance.py"
    ).read_text(encoding="utf-8")

    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
