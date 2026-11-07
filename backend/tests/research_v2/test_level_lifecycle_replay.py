from decimal import Decimal
from app.domains.research_v2.contracts import MarketTimeframe
from app.domains.research_v2.market_structure import SwingKind
from app.domains.research_v2.support_resistance import (
    DEFAULT_SUPPORT_RESISTANCE_CONFIG as CONFIG, LevelSourceEvidence, LevelSourceKind,
    LevelRole, LevelLifecycle, _Candidate, _build_zone, _reactions, _timeframe_selected,
)
from tests.research_v2.helpers import frame


def seed(f, origin=0, confirmation=0, identity='a'):
    c, k = f.confirmed_candles[origin], f.confirmed_candles[confirmation]
    return _Candidate(LevelSourceEvidence(source_id=identity*64,timeframe=f.timeframe,
        kind=LevelSourceKind.INTERNAL_SWING,swing_kind=SwingKind.LOW,
        price=c.low,origin_candle_id=c.candle_id,confirmation_candle_id=k.candle_id,
        occurred_at=c.end_at,confirmed_at=k.end_at,origin_index=origin,confirmed_index=confirmation,atr14=Decimal('2')),
        float(c.low),float(min(c.open,c.close)))


def zone(values, *, developing=None, extra_source=None):
    f=frame(MarketTimeframe.DAILY,values,developing_close=developing,half_range=1)
    group=[seed(f)]
    if extra_source:group.append(seed(f,*extra_source,'b'))
    z=_build_zone(group,f,[2.0]*len(values),f.confirmed_candles[-1].close,CONFIG)
    return f,z


def test_close_outside_zone_but_inside_buffer_does_not_flip_role():
    _,z=zone([100,100,98.9])
    assert not z.breaks
    assert z.current_role == LevelRole.SUPPORT


def test_confirmed_break_survives_return_inside_zone():
    _,z=zone([100,98,99.5])
    assert len(z.breaks)==1
    assert z.current_role==LevelRole.RESISTANCE
    assert z.lifecycle==LevelLifecycle.ROLE_FLIP_PENDING
    assert _timeframe_selected((z,)).nearest_resistance is None


def test_flip_back_to_origin_requires_new_retest():
    _,z=zone([100,98,102,100])
    assert len(z.breaks)==2 and z.current_role==LevelRole.SUPPORT
    assert z.lifecycle==LevelLifecycle.ROLE_FLIP_PENDING


def test_live_probe_cannot_reactivate_a_broken_zone():
    _,z=zone([100,98],developing=105)
    assert z.live_probe.state=='PENDING_CLOSE_BREAK'
    assert z.lifecycle==LevelLifecycle.BROKEN
    assert _timeframe_selected((z,)).nearest_resistance is None


def test_cluster_geometry_never_replays_before_last_source_confirmation():
    f,z=zone([100,100,98,100,100,100,100],extra_source=(1,5))
    assert z.confirmed_at==f.confirmed_candles[5].end_at
    assert not z.breaks
    assert all(r.entered_at>z.confirmed_at for r in z.reactions)


def test_reaction_strength_is_not_backdated_to_first_departure():
    f=frame(MarketTimeframe.DAILY,[105,100,104,108,106,105,106,107],half_range=.4)
    def run(n):
        prefix=f.model_copy(update={'confirmed_candles':f.confirmed_candles[:n], 'confirmed_through':f.confirmed_candles[n-1].end_at})
        return _reactions('a'*64,prefix,99.5,100.5,LevelRole.SUPPORT,0,[2.0]*n,CONFIG)
    assert not run(4)
    full=run(8)
    assert full[0].resolution_index==6
    assert full[0].bars_to_departure==1
    assert full[0]==run(7)[0]


def test_three_confirmed_crossings_retire_zone():
    _,z=zone([100,98,102,98])
    assert len(z.breaks)==3
    assert z.lifecycle==LevelLifecycle.RETIRED


def test_completed_opposite_side_retest_confirms_resistance_flip():
    _,z=zone([100,98,99.5,96,95,95,95,95])
    assert z.current_role==LevelRole.RESISTANCE
    assert z.lifecycle==LevelLifecycle.FLIPPED_RESISTANCE
    assert z.reactions[-1].entered_at>z.breaks[-1].confirmed_at
    assert _timeframe_selected((z,)).nearest_resistance==z


def test_completed_retest_confirms_flip_back_to_support():
    _,z=zone([100,98,102,100,104,105,106,106,106])
    assert z.current_role==LevelRole.SUPPORT
    assert z.lifecycle==LevelLifecycle.FLIPPED_SUPPORT
    assert z.reactions[-1].entered_at>z.breaks[-1].confirmed_at
