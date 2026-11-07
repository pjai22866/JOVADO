"""Retrospective, source-frozen paper replay; not a point-in-time portfolio backtest."""
import json,hashlib
from pathlib import Path
from collections import Counter
from decimal import Decimal
from app.domains.research_v2.contracts import CanonicalMarketSnapshot,DataStatus
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.domains.research_v2.orchestrator import ResearchOrchestrationRequest,build_canonical_research_report
from app.domains.research_v2.execution_replay import ReleasedReplayPlan,ReplayAssumptions,replay_plan,release_identity
import argparse
parser=argparse.ArgumentParser(description='Offline cutoff replay of selected plans; no providers, scanners, orders or actual-fill claim.')
parser.add_argument('--input-dir',required=True,type=Path);parser.add_argument('--output-dir',required=True,type=Path)
args=parser.parse_args()
if args.input_dir.resolve()==args.output_dir.resolve():parser.error('Evidence output must be separate from frozen inputs')
paths=sorted(args.input_dir.glob('*-snapshot.json'))
if not paths:parser.error('No frozen canonical snapshots found')
out=args.output_dir;out.mkdir(parents=True,exist_ok=True)
results=[];cases=[]
for path in paths:
 original=CanonicalMarketSnapshot.model_validate_json(path.read_text());fifteen=original.timeframes[-1].confirmed_candles
 for fraction in [.5,.6,.7,.8,.9]:
  cutoff=fifteen[int(len(fifteen)*fraction)-1].end_at
  frames=[]
  for f in original.timeframes:
   bars=tuple(c for c in f.confirmed_candles if c.end_at<=cutoff)
   frames.append(f.model_copy(update={'confirmed_candles':bars,'confirmed_through':bars[-1].end_at,'developing_candle':None,'completion_ratio':None}))
  s=build_canonical_snapshot(instrument=original.instrument,as_of=cutoff,exchange_session_date=cutoff.date(),timeframes=frames)
  r=build_canonical_research_report(ResearchOrchestrationRequest(snapshot=s))
  ready=0
  assert not any(f.errors for f in r.level_validation.timeframes), 'Level checks failed at cutoff'
  for lane in r.strategy_registry.lanes:
   c=next((c for c in lane.candidates if c.candidate_id==lane.preferred_candidate_id),None)
   if not c or not c.entry_ready or lane.conflict:continue
   ready+=1;f=next(f for f in frames if f.timeframe==lane.timeframe);future=next(f for f in original.timeframes if f.timeframe==lane.timeframe)
   for name,costs in [('costs_unknown',ReplayAssumptions(minimum_entry_reward_to_risk=r.strategy_registry.personal_profile.minimum_reward_to_risk)),('illustrative_5bps_each',ReplayAssumptions(slippage_bps=Decimal(5),all_in_cost_bps=Decimal(5),minimum_entry_reward_to_risk=r.strategy_registry.personal_profile.minimum_reward_to_risk))]:
    release=ReleasedReplayPlan(plan_id=release_identity(s.snapshot_id,c.candidate_id,name),symbol=r.symbol,timeframe=lane.timeframe,
       family=c.family.value,direction=c.direction,released_at=cutoff,signal_confirmed_at=f.confirmed_through,
       anchor_candle_id=f.confirmed_candles[-1].candle_id,snapshot_id=s.snapshot_id,plan=c.plan,assumptions=costs)
    result=replay_plan(release,future.confirmed_candles)
    assert result.entry_at is None or result.entry_at>=cutoff
    assert result.actual_fill_verified is False
    if name=='costs_unknown':assert result.net_per_share is None
    results.append({'scenario':name,'release':release.model_dump(mode='json'),'result':result.model_dump(mode='json')})
  cases.append({'symbol':r.symbol,'cutoff':cutoff.isoformat(),'selected_ready_lanes':ready,'input_sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
 print(original.instrument.trading_symbol,'complete',flush=True)
summary={'scope':'Retrospective cutoff replay on frozen provider candles. Future bars excluded from candidate generation. Corporate adjustments, provider revisions, calendar coverage and market/sector supplemental point-in-time context are not certified. Not actual fills or an unbiased portfolio backtest. Selected plans may overlap; no win-rate aggregation. Five bps per leg/slippage is illustrative, not verified broker pricing.',
 'cutoff_cases':cases,'scenarios':results,'state_counts':{name:dict(Counter(v['result']['state'] for v in results if v['scenario']==name)) for name in ['costs_unknown','illustrative_5bps_each']}}
(out/'walk-forward.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary['state_counts']))
