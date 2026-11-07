"""Independent arithmetic/lineage checks, not an external-feed parity certificate."""
from decimal import Decimal
from hashlib import sha256
from statistics import median
from typing import Literal

from app.domains.research_v2.contracts import CanonicalMarketSnapshot, ContractModel, MarketTimeframe
from app.domains.research_v2.support_resistance import SupportResistanceReport, SupportResistanceConfig, DEFAULT_SUPPORT_RESISTANCE_CONFIG


class TimeframeLevelValidation(ContractModel):
    timeframe: MarketTimeframe
    status: Literal['CHECKS_PASSED', 'REVIEW_REQUIRED', 'FAILED', 'UNAVAILABLE']
    zones_checked: int
    source_candles_checked: int
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


class LevelValidationReport(ContractModel):
    version: str = 'jovado-level-validation-1.1.0'
    snapshot_id: str
    level_report_id: str
    input_sha256: str
    settings_sha256: str
    external_indicator_parity: Literal['NOT_VERIFIED'] = 'NOT_VERIFIED'
    timeframes: tuple[TimeframeLevelValidation, ...]
    scope: str = 'Checks candle provenance, confirmation timing, zone arithmetic, buffered break sequence, reaction timing and close buffers on this input. Does not certify feed accuracy, LuxAlgo equality or trading outcomes.'


def validate_level_calculations(snapshot: CanonicalMarketSnapshot, report: SupportResistanceReport,
                                config: SupportResistanceConfig = DEFAULT_SUPPORT_RESISTANCE_CONFIG) -> LevelValidationReport:
    frames = {f.timeframe: f for f in snapshot.timeframes}
    results = []
    tolerance = Decimal('0.0002')  # reported levels have four decimal places
    for levels in report.timeframes:
        frame = frames[levels.timeframe]
        errors, warnings = [], []
        if report.snapshot_id != snapshot.snapshot_id or report.symbol != snapshot.instrument.trading_symbol:
            errors.append('report_snapshot_mismatch')
        bars = frame.confirmed_candles
        by_id = {b.candle_id: b for b in bars}
        # Separate Decimal implementation of Wilder ATR; do not call engine helpers.
        ranges = [max(b.high-b.low, abs(b.high-bars[i-1].close), abs(b.low-bars[i-1].close)) if i else b.high-b.low for i,b in enumerate(bars)]
        atr = None
        atrs = [None] * len(bars)
        if len(ranges) >= config.atr_period:
            atr = sum(ranges[:config.atr_period]) / config.atr_period
            atrs[config.atr_period-1] = atr
            for i, value in enumerate(ranges[config.atr_period:], config.atr_period):
                atr = (atr * (config.atr_period - 1) + value) / config.atr_period
                atrs[i] = atr
        source_count = 0
        for zone in levels.zones:
            seeds, prices = [], []
            if zone.timeframe != frame.timeframe or zone.lower > zone.upper or zone.lower <= 0:
                errors.append(f'{zone.zone_id}:invalid_zone')
            if not zone.sources:
                errors.append(f'{zone.zone_id}:no_source_evidence')
            for source in zone.sources:
                origin, confirmation = by_id.get(source.origin_candle_id), by_id.get(source.confirmation_candle_id)
                if origin is None or confirmation is None:
                    errors.append(f'{zone.zone_id}:source_candle_missing')
                    continue
                source_count += 1
                if (source.timeframe != frame.timeframe or source.occurred_at != origin.end_at
                    or source.confirmed_at != confirmation.end_at or source.confirmed_at < source.occurred_at
                    or source.confirmed_at > snapshot.as_of or source.confirmed_at > (frame.confirmed_through or snapshot.as_of)):
                    errors.append(f'{zone.zone_id}:source_confirmation_mismatch')
                if (source.origin_index >= len(bars) or source.confirmed_index >= len(bars)
                    or bars[source.origin_index].candle_id != origin.candle_id
                    or bars[source.confirmed_index].candle_id != confirmation.candle_id):
                    errors.append(f'{zone.zone_id}:source_index_mismatch')
                low = source.swing_kind == 'LOW'
                expected_price = origin.low if low else origin.high
                if abs(source.price - expected_price) > tolerance:
                    errors.append(f'{zone.zone_id}:source_price_mismatch')
                seeds.append((origin.low, min(origin.open, origin.close)) if low else (max(origin.open, origin.close), origin.high))
                prices.append(source.price)
            if seeds:
                center = median(prices)
                lower, upper = max(min(s[0] for s in seeds), center * Decimal('0.0001')), max(s[1] for s in seeds)
                if any(abs(a-b) > tolerance for a,b in [(zone.lower,lower),(zone.upper,upper),(zone.center,center)]):
                    errors.append(f'{zone.zone_id}:zone_bounds_mismatch')
            if zone.sources:
                birth = max(source.confirmed_index for source in zone.sources)
                known_at = max(source.confirmed_at for source in zone.sources)
                if zone.confirmed_at != known_at:
                    errors.append(f'{zone.zone_id}:zone_confirmation_backdated')
                role, expected_breaks = zone.origin_role, []
                for i in range(birth+1, len(bars)):
                    if atrs[i] is None or atrs[i] <= 0:
                        continue
                    boundary = zone.lower-atrs[i]*config.invalidation_buffer_atr if role == 'SUPPORT' else zone.upper+atrs[i]*config.invalidation_buffer_atr
                    crossed = bars[i].close < boundary if role == 'SUPPORT' else bars[i].close > boundary
                    if crossed:
                        new_role = 'RESISTANCE' if role == 'SUPPORT' else 'SUPPORT'
                        expected_breaks.append((bars[i],role,new_role,boundary))
                        role = new_role
                if len(expected_breaks) != len(zone.breaks) or role != zone.current_role:
                    errors.append(f'{zone.zone_id}:buffered_role_sequence_mismatch')
                for expected,event in zip(expected_breaks,zone.breaks):
                    candle,prior,new,boundary = expected
                    if (event.candle_id != candle.candle_id or event.confirmed_at != candle.end_at
                        or event.prior_role != prior or event.potential_new_role != new
                        or event.close != candle.close or abs(event.required_close-boundary) > tolerance):
                        errors.append(f'{zone.zone_id}:break_confirmation_mismatch')
                for reaction in zone.reactions:
                    entry = by_id.get(reaction.entry_candle_id)
                    resolution = by_id.get(reaction.resolution_candle_id)
                    if (entry is None or resolution is None or reaction.entered_at != entry.end_at
                        or reaction.resolved_at != resolution.end_at or reaction.entered_at <= known_at
                        or reaction.resolved_at < reaction.entered_at or reaction.resolved_at > (frame.confirmed_through or snapshot.as_of)):
                        errors.append(f'{zone.zone_id}:reaction_timing_mismatch')
                    if not reaction.close_crossed_invalidation and reaction.resolution_index != reaction.entry_index+config.reaction_window_bars:
                        errors.append(f'{zone.zone_id}:reaction_strength_backdated')
                if zone.lifecycle in {'FLIPPED_SUPPORT','FLIPPED_RESISTANCE'}:
                    last = zone.breaks[-1] if zone.breaks else None
                    if last is None or not any(r.role_at_test==zone.current_role and r.entered_at>last.confirmed_at and r.resolved_at <= (frame.confirmed_through or snapshot.as_of) and r.kind in {'STRONG_REACTION','VALID_REACTION','WICK_SWEEP_RECLAIM'} for r in zone.reactions):
                        errors.append(f'{zone.zone_id}:flip_without_confirmed_retest')
            if atr is not None:
                expected = zone.lower - atr*config.invalidation_buffer_atr if zone.current_role == 'SUPPORT' else zone.upper + atr*config.invalidation_buffer_atr
                actual = zone.invalidation_close if zone.current_role == 'SUPPORT' else zone.breakout_acceptance_close
                if actual is None or abs(actual-expected) > tolerance:
                    errors.append(f'{zone.zone_id}:close_buffer_mismatch')
            else:
                warnings.append('atr_warmup_unavailable')
        ids = {z.zone_id: z for z in levels.zones}
        for name in ('nearest_support','nearest_resistance','next_major_support','next_major_resistance'):
            selected = getattr(levels.selected,name)
            if selected is not None and (selected.zone_id not in ids or selected != ids[selected.zone_id]
                or selected.lifecycle in {'BROKEN','RETIRED','ROLE_FLIP_PENDING'}
                or selected.current_role != ('SUPPORT' if name.endswith('support') else 'RESISTANCE')):
                errors.append(f'{name}:selected_zone_mismatch')
        support, resistance = levels.selected.nearest_support, levels.selected.nearest_resistance
        if support and resistance and max(support.lower,resistance.lower) <= min(support.upper,resistance.upper):
            warnings.append('selected_support_resistance_overlap')
        warnings.extend(f for f in frame.quality_flags if any(token in f for token in ('unknown','unverified','unavailable')))
        if frame.status != 'READY' or levels.status != 'READY' or not bars or not levels.zones:
            warnings.append(frame.reason or levels.reason or 'no_confirmed_zones')
            status = 'UNAVAILABLE'
        else:
            status = 'REVIEW_REQUIRED' if warnings else 'CHECKS_PASSED'
        if errors:
            status = 'FAILED'
        results.append(TimeframeLevelValidation(timeframe=frame.timeframe,status=status,zones_checked=len(levels.zones),
            source_candles_checked=source_count,errors=tuple(sorted(set(errors))),warnings=tuple(sorted(set(warnings)))))
    return LevelValidationReport(snapshot_id=snapshot.snapshot_id,level_report_id=report.report_id,
        input_sha256=sha256(snapshot.model_dump_json().encode()).hexdigest(),
        settings_sha256=sha256(config.model_dump_json().encode()).hexdigest(),timeframes=tuple(results))
