from decimal import Decimal

from app.domains.research_v2.contracts import TIMEFRAME_ORDER
from app.domains.research_v2.level_validation import validate_level_calculations
from app.domains.research_v2.support_resistance import analyze_support_resistance
from tests.research_v2.helpers import snapshot
from tests.research_v2.test_support_resistance import BULLISH


def fixture():
    value = snapshot({tf: BULLISH for tf in TIMEFRAME_ORDER})
    return value, analyze_support_resistance(value)


def mutated(report, zone):
    frame = report.timeframes[-1]
    return report.model_copy(update={'timeframes':(*report.timeframes[:-1],frame.model_copy(update={'zones':(zone,*frame.zones[1:])}))})


def test_independent_arithmetic_matches_all_five_timeframes():
    value, report = fixture()
    audit = validate_level_calculations(value,report)
    assert len(audit.timeframes) == 5
    assert all(not f.errors and f.zones_checked and f.source_candles_checked for f in audit.timeframes)
    assert audit.external_indicator_parity == 'NOT_VERIFIED'
    assert len(audit.input_sha256) == 64


def test_wrong_close_buffer_and_bounds_are_detected():
    value, report = fixture()
    z = report.timeframes[-1].zones[0]
    for update, expected in [({'upper':z.upper+10},'zone_bounds_mismatch'),
                             ({'invalidation_close':Decimal('1'),'breakout_acceptance_close':Decimal('1')},'close_buffer_mismatch')]:
        audit = validate_level_calculations(value,mutated(report,z.model_copy(update=update)))
        assert audit.timeframes[-1].status == 'FAILED'
        assert any(expected in e for e in audit.timeframes[-1].errors)


def test_wrong_source_price_and_confirmation_time_are_detected():
    value, report = fixture()
    z = report.timeframes[-1].zones[0]
    source = z.sources[0]
    from datetime import timedelta
    bad = source.model_copy(update={'price':source.price+1,'confirmed_at':value.as_of+timedelta(days=1)})
    audit = validate_level_calculations(value,mutated(report,z.model_copy(update={'sources':(bad,*z.sources[1:])})))
    assert any('source_price_mismatch' in e for e in audit.timeframes[-1].errors)
    assert any('source_confirmation_mismatch' in e for e in audit.timeframes[-1].errors)


def test_cross_snapshot_and_selected_zone_copy_are_detected():
    value, report = fixture()
    wrong = report.model_copy(update={'snapshot_id':'f'*64})
    assert all(f.status == 'FAILED' for f in validate_level_calculations(value,wrong).timeframes)
    frame = report.timeframes[-1]
    z = frame.selected.nearest_support or frame.selected.nearest_resistance
    field = 'nearest_support' if z.current_role == 'SUPPORT' else 'nearest_resistance'
    bad = frame.model_copy(update={'selected':frame.selected.model_copy(update={field:z.model_copy(update={'lower':z.lower+1})})})
    wrong = report.model_copy(update={'timeframes':(*report.timeframes[:-1],bad)})
    assert any('selected_zone_mismatch' in e for e in validate_level_calculations(value,wrong).timeframes[-1].errors)


def test_missing_timeframes_are_unavailable_not_passed():
    value = snapshot({tf:BULLISH[:5] for tf in TIMEFRAME_ORDER})
    audit = validate_level_calculations(value,analyze_support_resistance(value))
    assert all(f.status == 'UNAVAILABLE' for f in audit.timeframes)


def test_backdated_zone_confirmation_and_wrong_role_are_detected():
    from datetime import timedelta
    value, report = fixture()
    z = report.timeframes[-1].zones[0]
    early = z.model_copy(update={'confirmed_at':z.confirmed_at-timedelta(minutes=1)})
    errors = validate_level_calculations(value,mutated(report,early)).timeframes[-1].errors
    assert any('zone_confirmation_backdated' in error for error in errors)
    wrong_role = 'RESISTANCE' if z.current_role == 'SUPPORT' else 'SUPPORT'
    errors = validate_level_calculations(value,mutated(report,z.model_copy(update={'current_role':wrong_role}))).timeframes[-1].errors
    assert any('buffered_role_sequence_mismatch' in error for error in errors)


def test_reaction_resolution_cannot_precede_observation_window():
    value, report = fixture()
    f=report.timeframes[-1]
    z=next(z for z in f.zones if any(not r.close_crossed_invalidation for r in z.reactions))
    r=next(r for r in z.reactions if not r.close_crossed_invalidation)
    bad=r.model_copy(update={'resolution_index':r.entry_index})
    changed=z.model_copy(update={'reactions':tuple(bad if item.reaction_id==r.reaction_id else item for item in z.reactions)})
    changed_frame=f.model_copy(update={'zones':tuple(changed if item.zone_id==z.zone_id else item for item in f.zones)})
    bad_report=report.model_copy(update={'timeframes':(*report.timeframes[:-1],changed_frame)})
    errors=validate_level_calculations(value,bad_report).timeframes[-1].errors
    assert any('reaction_strength_backdated' in error for error in errors)
