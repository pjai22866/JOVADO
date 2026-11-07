"""Read-only replay of frozen canonical inputs; no credentials or provider calls.

Run with PYTHONPATH=backend and --input-dir /path/to/frozen-snapshots
--output-dir /path/to/new-evidence. Existing input reports are never overwritten.
"""
import argparse
import hashlib
import json
from pathlib import Path

from app.domains.research_v2.contracts import CanonicalMarketSnapshot
from app.domains.research_v2.level_validation import validate_level_calculations
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.domains.research_v2.support_resistance import analyze_support_resistance
from app.domains.research_v2.versions import SUPPORT_RESISTANCE_ENGINE_VERSION


def replay(path: Path, output: Path) -> dict:
    snapshot = CanonicalMarketSnapshot.model_validate_json(path.read_text())
    full = analyze_support_resistance(snapshot)
    audit = validate_level_calculations(snapshot, full)
    differences, common, break_count, reaction_count = [], 0, 0, 0
    for fraction in (.5,.75):
        frames=[]
        for frame in snapshot.timeframes:
            bars=frame.confirmed_candles[:max(1,int(len(frame.confirmed_candles)*fraction))]
            frames.append(frame.model_copy(update={'confirmed_candles':bars,'confirmed_through':bars[-1].end_at if bars else None,
                'developing_candle':None,'completion_ratio':None}))
        prefix=build_canonical_snapshot(instrument=snapshot.instrument,as_of=snapshot.as_of,
            exchange_session_date=snapshot.exchange_session_date,timeframes=frames)
        partial=analyze_support_resistance(prefix)
        partial_audit=validate_level_calculations(prefix,partial)
        for f in partial_audit.timeframes:
            differences.extend(f'{fraction}:{f.timeframe}:{e}' for e in f.errors)
        full_frames={f.timeframe:f for f in full.timeframes}
        for f in partial.timeframes:
            full_zones={z.zone_id:z for z in full_frames[f.timeframe].zones}
            end=next(frame.confirmed_through for frame in prefix.timeframes if frame.timeframe==f.timeframe)
            for z in f.zones:
                other=full_zones.get(z.zone_id)
                if other is None:continue  # only compare unchanged zone geometry
                common+=1
                earlier_breaks=tuple(b for b in other.breaks if b.confirmed_at<=end)
                earlier_reactions=tuple(r for r in other.reactions if r.resolved_at<=end)
                break_count+=len(earlier_breaks)
                reaction_count+=len(earlier_reactions)
                if tuple(z.breaks)!=earlier_breaks:differences.append(f'{fraction}:{f.timeframe}:{z.zone_id}:break_prefix_changed')
                if tuple(z.reactions)!=earlier_reactions:differences.append(f'{fraction}:{f.timeframe}:{z.zone_id}:reaction_prefix_changed')
    output.mkdir(parents=True,exist_ok=True)
    symbol=snapshot.instrument.trading_symbol
    (output/f'{symbol}-levels.json').write_text(full.model_dump_json(indent=2))
    (output/f'{symbol}-audit.json').write_text(audit.model_dump_json(indent=2))
    return {'symbol':symbol,'input_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'timeframes':len(full.timeframes),'zones':sum(f.zones_checked for f in audit.timeframes),
        'audit_errors':[e for f in audit.timeframes for e in f.errors],
        'common_zone_prefix_comparisons':common,'break_records_compared':break_count,
        'reaction_records_compared':reaction_count,'prefix_differences':differences}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-dir',required=True,type=Path)
    parser.add_argument('--output-dir',required=True,type=Path)
    args=parser.parse_args()
    if args.input_dir.resolve()==args.output_dir.resolve():parser.error('Output must be separate from frozen input evidence')
    paths=sorted(args.input_dir.glob('*-snapshot.json'))
    if not paths:parser.error('No frozen canonical snapshots found')
    rows=[]
    for path in paths:
        row=replay(path,args.output_dir);rows.append(row);print(json.dumps(row),flush=True)
    payload={'engine_version':SUPPORT_RESISTANCE_ENGINE_VERSION,'prefix_fractions':[.5,.75],
        'scope':'Local lifecycle replay and arithmetic/lineage checks on frozen inputs. Prefix equality covers unchanged zone IDs only, not TradingView parity or profitability. Analysis as_of stays fixed; only supplied confirmed candle histories are truncated.', 'results':rows}
    (args.output_dir/'lifecycle-replay.json').write_text(json.dumps(payload,indent=2))
    if any(r['audit_errors'] or r['prefix_differences'] for r in rows):raise SystemExit(1)


if __name__=='__main__':main()
