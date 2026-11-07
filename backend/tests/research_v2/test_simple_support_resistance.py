from decimal import Decimal

from app.domains.research_v2.contracts import DataStatus, MarketTimeframe, TIMEFRAME_ORDER
from app.domains.research_v2.simple_support_resistance import analyze_frame, analyze_simple_support_resistance
from tests.research_v2.helpers import frame, snapshot

# Repeated closing-price valleys at 100 and peaks at 110, separated by full swings.
CLOSES = [105, 104, 102, 100, 102, 104, 106, 108, 110, 108, 106, 104, 102, 100.1, 102, 104, 106, 108, 110.1, 108, 106, 105, 104]


def test_repeated_turning_points_produce_two_bands_and_shared_selections():
    report = analyze_simple_support_resistance(snapshot({tf: CLOSES for tf in TIMEFRAME_ORDER}))
    ids = set()
    for item in report.timeframes:
        assert item.support is not None and item.resistance is not None
        assert item.support.lower < Decimal("100") < item.support.upper
        assert item.resistance.lower < Decimal("110") < item.resistance.upper
        for zone in (item.support, item.resistance):
            assert zone in item.zones
            assert len(set(zone.turning_point_ids)) >= 2
            assert zone.zone_id not in ids
            ids.add(zone.zone_id)


def test_single_turn_is_not_a_zone_and_monotonic_history_is_empty():
    assert not analyze_frame(frame(MarketTimeframe.DAILY, CLOSES[:13]), "x").zones
    assert not analyze_frame(frame(MarketTimeframe.DAILY, list(range(100, 150))), "x").zones


def test_confirmation_is_delayed_and_developing_candle_cannot_create_zone():
    before = analyze_frame(frame(MarketTimeframe.DAILY, CLOSES[:16], developing_close=140), "x")
    after = analyze_frame(frame(MarketTimeframe.DAILY, CLOSES[:17]), "x")
    assert not before.zones
    assert len(after.zones) == 1
    assert after.zones[0].established_at == frame(MarketTimeframe.DAILY, CLOSES[:17]).confirmed_candles[-1].end_at


def test_wick_probe_does_not_break_zone():
    source = frame(MarketTimeframe.DAILY, CLOSES)
    original = analyze_frame(source, "x")
    bars = list(source.confirmed_candles)
    bars[-1] = bars[-1].model_copy(update={"low": Decimal("80"), "high": Decimal("140")})
    changed = analyze_frame(source.model_copy(update={"confirmed_candles": tuple(bars)}), "x")
    assert changed.support == original.support
    assert changed.resistance == original.resistance


def test_close_break_withholds_until_later_retest_rejects():
    source = frame(MarketTimeframe.DAILY, CLOSES + [98, 100, 98])
    bars = list(source.confirmed_candles)
    broken = analyze_frame(source.model_copy(update={"confirmed_candles": tuple(bars[:-2]), "confirmed_through": bars[-3].end_at}), "x")
    old_support = next(z for z in broken.zones if z.role == "SUPPORT")
    assert old_support.state == "AWAITING_RETEST"
    assert broken.support is None
    # Retest on the later bearish candle, with high reaching the old band.
    bars[-1] = bars[-1].model_copy(update={"open": Decimal("100"), "high": Decimal("101")})
    result = analyze_frame(source.model_copy(update={"confirmed_candles": tuple(bars)}), "x")
    flipped = next(z for z in result.zones if z.zone_id == old_support.zone_id)
    assert flipped.role == "RESISTANCE" and flipped.state == "FLIPPED"
    assert flipped.retest_at > flipped.break_at


def test_three_full_crosses_retire_zone():
    result = analyze_frame(frame(MarketTimeframe.DAILY, CLOSES + [98, 104, 98]), "x")
    assert any(z.crosses == 3 and z.state == "RETIRED" for z in result.zones)


def test_stale_history_never_publishes_active_zones():
    source = frame(MarketTimeframe.DAILY, CLOSES).model_copy(update={"status": DataStatus.STALE})
    result = analyze_frame(source, "x")
    assert not result.zones and result.support is None and result.resistance is None


def test_append_does_not_move_established_boundaries_or_confirmation_time():
    source = frame(MarketTimeframe.DAILY, CLOSES + [106, 108, 110, 108, 106, 104])
    prefix = source.model_copy(update={"confirmed_candles": source.confirmed_candles[:23], "confirmed_through": source.confirmed_candles[22].end_at})
    old = analyze_frame(prefix, "x")
    new = {z.zone_id: z for z in analyze_frame(source, "x").zones}
    for zone in old.zones:
        later = new[zone.zone_id]
        assert (later.lower, later.upper, later.established_at) == (zone.lower, zone.upper, zone.established_at)


def test_first_touch_broken_before_second_turn_cannot_establish_support():
    closes = [105,104,102,100,102,104,106,108,110,108,106,104,98,90,98,104,106,108,110,108,106,104,102,100,102,104,106]
    result = analyze_frame(frame(MarketTimeframe.DAILY, closes), "x")
    assert not any(z.role == "SUPPORT" and z.lower < Decimal("100") < z.upper for z in result.zones)
