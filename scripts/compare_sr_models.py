"""Offline, observation-time S/R comparison. Never wired into the application.

Guardeer candidates are named source excerpts with confirmed-bar adaptations,
not a port or TradingView parity claim for the full supplied indicator.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

from app.domains.research_v2.contracts import CanonicalMarketSnapshot
from app.domains.research_v2.simple_support_resistance import analyze_frame


@dataclass(frozen=True)
class Level:
    id: str
    role: str
    lower: float
    upper: float
    origin: int
    available: int


def mean_tr(bars, end):
    start = max(0, end - 13)
    return sum(max(float(b.high-b.low), abs(float(b.high-bars[k-1].close)), abs(float(b.low-bars[k-1].close))) if k else float(b.high-b.low)
               for k, b in enumerate(bars[:end+1]) if k >= start) / (end-start+1)


def guardeer_high_low(bars, length=50):
    """zhl + upphl/dnphl excerpt: alternating extrema, then trailing extremes.

The source seeds high/low on its first bar and updates extremes each bar. We
preserve that behaviour; after warmup, freeze the displayed values at each
observation. Labels drawn back at an origin do not imply earlier availability.
"""
    state = None  # Pine out[1] is na until the first qualifying state.
    high, low = float(bars[0].high), float(bars[0].low)
    hi_origin = lo_origin = 0
    hi_available = lo_available = 0
    rows = []
    for i, bar in enumerate(bars):
        if i >= length:
            p = i-length
            upper = max(b.high for b in bars[p+1:i+1])
            lower = min(b.low for b in bars[p+1:i+1])
            next_state = 0 if bars[p].high > upper else 1 if bars[p].low < lower else state
            if state is not None and next_state != state:
                if next_state == 0:
                    high, hi_origin, hi_available = float(bars[p].high), p, i
                else:
                    low, lo_origin, lo_available = float(bars[p].low), p, i
            state = next_state
        if float(bar.high) >= high:
            high, hi_origin, hi_available = float(bar.high), i, i
        if float(bar.low) <= low:
            low, lo_origin, lo_available = float(bar.low), i, i
        rows.append((Level(f'high:{hi_origin}:{high}', 'RESISTANCE',high,high,hi_origin,hi_available),
                     Level(f'low:{lo_origin}:{low}', 'SUPPORT',low,low,lo_origin,lo_available)))
    return rows


def confirmed_pivot_rows(bars, radius=5):
    """Internal 5/5 high/low pivots; experimental S/R selection adapter.

Guardeer uses these for structure, not the repeated-close zone method. Discard
on the first buffered close break. No invented role reversal. This adapter is
explicitly distinct from the full Guardeer indicator.
"""
    levels = []
    result = []
    for i, bar in enumerate(bars):
        atr = mean_tr(bars,i)
        levels = [z for z in levels if (float(bar.close)>=z.lower-.15*atr if z.role=='SUPPORT' else float(bar.close)<=z.upper+.15*atr)]
        p=i-radius
        if p>=radius:
            left=bars[p-radius:p];right=bars[p+1:i+1]
            # Pine tie convention: strictly above right, not below left.
            if all(bars[p].high>=b.high for b in left) and all(bars[p].high>b.high for b in right):
                price=float(bars[p].high)
                if float(bar.close)<=price+.15*atr: levels.append(Level(f'ph:{p}','RESISTANCE',price,price,p,i))
            if all(bars[p].low<=b.low for b in left) and all(bars[p].low<b.low for b in right):
                price=float(bars[p].low)
                if float(bar.close)>=price-.15*atr: levels.append(Level(f'pl:{p}','SUPPORT',price,price,p,i))
        result.append(tuple(levels))
    return result


def select(levels, close):
    supports=[z for z in levels if z.role=='SUPPORT' and z.upper<close]
    resistances=[z for z in levels if z.role=='RESISTANCE' and z.lower>close]
    return [z for z in (max(supports,key=lambda z:z.upper,default=None),min(resistances,key=lambda z:z.lower,default=None)) if z]


def evaluate(bars, issued, z, atr, end, touch_window=20, reaction_window=10, reaction_atr=1):
    """Frozen band, first future touch, then close-based outcomes.

Reaction = a later CLOSE 1 ATR beyond the favourable band edge. Failure = a
CLOSE .15 ATR past its adverse edge. Touch-bar favourable moves are excluded;
its adverse close counts. No OHLC path assumption or hypothetical trade P&L.
The band must be within 3 ATR at issue and above/below the issuing close.
"""
    touch=None
    last=min(end,issued+touch_window)
    for k in range(issued+1,last+1):
        b=bars[k]
        # A session jump entirely past a band is not an executed touch.
        gap=(float(b.high)<z.lower if z.role=='SUPPORT' else float(b.low)>z.upper)
        if gap:
            return dict(outcome='GAP_THROUGH',touch=None,resolved=k)
        if float(b.low)<=z.upper and float(b.high)>=z.lower:
            touch=k;break
    if touch is None:
        return dict(outcome='NO_TOUCH' if last==issued+touch_window else 'CENSORED_BEFORE_TOUCH',touch=None,resolved=last)
    favourable=lambda c: c>=z.upper+reaction_atr*atr if z.role=='SUPPORT' else c<=z.lower-reaction_atr*atr
    failed=lambda c: c<z.lower-.15*atr if z.role=='SUPPORT' else c>z.upper+.15*atr
    if failed(float(bars[touch].close)):
        return dict(outcome='CLOSE_BREAK',touch=touch,resolved=touch)
    for k in range(touch+1,min(end,touch+reaction_window)+1):
        close=float(bars[k].close)
        if failed(close):return dict(outcome='CLOSE_BREAK',touch=touch,resolved=k)
        if favourable(close):return dict(outcome='REACTION_1ATR',touch=touch,resolved=k)
    complete=end>=touch+reaction_window
    return dict(outcome='NO_DECISION_10_BARS' if complete else 'CENSORED_AFTER_TOUCH',touch=touch,resolved=min(end,touch+reaction_window))


def wilson(success, total):
    if not total:return None
    z=1.96;p=success/total;den=1+z*z/total
    center=(p+z*z/(2*total))/den
    half=z*((p*(1-p)/total+z*z/(4*total*total))**.5)/den
    return [round(100*(center-half),2),round(100*(center+half),2)]


def summarize(events, observations):
    counts=Counter(e['outcome'] for e in events)
    touched=[e for e in events if e['touch'] is not None and not e['outcome'].startswith('CENSORED')]
    successes=sum(e['outcome']=='REACTION_1ATR' for e in touched)
    return {'observations':len(observations),'observations_with_nearby_level':sum(o['nearby']>0 for o in observations),
            'nearby_coverage_pct':round(100*sum(o['nearby']>0 for o in observations)/len(observations),2) if observations else None,
            'distinct_evaluations':len(events),'outcomes':dict(counts),'completed_touches':len(touched),
            'reaction_pct_completed_touches':round(100*successes/len(touched),2) if touched else None,
            'descriptive_wilson_95_pct':wilson(successes,len(touched)),
            'median_issue_distance_atr':round(median(e['distance_atr'] for e in events),3) if events else None,
            'median_level_age_bars':median(e['age_bars'] for e in events) if events else None}


MODELS=['JOVADO_CLOSE_ZONES','GUARDEER_HL50_LINE','GUARDEER_HL50_BAND_ADAPTER','GUARDEER_PIVOT5_LINE_ADAPTER']


def compare_frame(frame, instrument_id, symbol):
    bars=frame.confirmed_candles;n=len(bars)
    hl=guardeer_high_low(bars);pivots=confirmed_pivot_rows(bars)
    indices={b.candle_id:i for i,b in enumerate(bars)}
    events=[];observations=[];seen=set()
    boundaries=[('DEVELOPMENT',59,int(n*.6)-1),('VALIDATION',int(n*.6),int(n*.8)-1),('HOLDOUT',int(n*.8),n-1)]
    for segment,start,end in boundaries:
        for i in range(max(59,start),end,5):
            atr=mean_tr(bars,i)
            if atr<=0:continue
            partial=frame.model_copy(update={'confirmed_candles':bars[:i+1],'confirmed_through':bars[i].end_at,'developing_candle':None,'completion_ratio':None})
            own=analyze_frame(partial,instrument_id)
            own_levels=[]
            for z in [own.support,own.resistance]:
                if z:
                    origin=max(indices[cid] for cid in z.turning_point_ids)
                    available=next(k for k,b in enumerate(bars[:i+1]) if b.end_at==z.established_at)
                    # Role-flip episodes retain a distinct identity; bounds never rewiden.
                    own_levels.append(Level(f'{z.zone_id}:{z.role}:{z.break_at}',z.role,float(z.lower),float(z.upper),origin,available))
            candidates={MODELS[0]:own_levels,MODELS[1]:hl[i],
                MODELS[2]:[Level(z.id,z.role,z.lower-.1*atr,z.upper+.1*atr,z.origin,z.available) for z in hl[i]],
                MODELS[3]:pivots[i]}
            for model,levels in candidates.items():
                chosen=select(levels,float(bars[i].close))
                nearby=[z for z in chosen if (float(bars[i].close)-z.upper if z.role=='SUPPORT' else z.lower-float(bars[i].close))/atr<=3]
                observations.append(dict(symbol=symbol,timeframe=frame.timeframe.value,segment=segment,model=model,index=i,nearby=len(nearby),selected=len(chosen),
                    median_distance_atr=median((abs(float(bars[i].close)-(z.upper if z.role=='SUPPORT' else z.lower))/atr for z in chosen)) if chosen else None))
                for z in nearby:
                    key=(model,z.id,z.role,segment)
                    if key in seen:continue
                    seen.add(key)
                    outcome=evaluate(bars,i,z,atr,end)
                    events.append(dict(symbol=symbol,timeframe=frame.timeframe.value,segment=segment,model=model,issued=i,issued_at=bars[i].end_at.isoformat(),
                        zone=asdict(z),atr=atr,distance_atr=abs(float(bars[i].close)-(z.upper if z.role=='SUPPORT' else z.lower))/atr,
                        age_bars=i-z.origin,segment_end=end,source_adjustment=frame.source.adjustment_mode.value if frame.source else 'UNAVAILABLE',**outcome))
    return events,observations


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input-dir',required=True,type=Path);p.add_argument('--output-dir',required=True,type=Path)
    p.add_argument('--pine-source',required=True,type=Path)
    args=p.parse_args();args.output_dir.mkdir(parents=True,exist_ok=True)
    if args.input_dir.resolve()==args.output_dir.resolve():p.error('Keep frozen inputs separate')
    paths=sorted(args.input_dir.glob('*-snapshot.json'));events=[];observations=[];inputs=[];source_bars={}
    if not paths:p.error('No frozen snapshots')
    for path in paths:
        snapshot=CanonicalMarketSnapshot.model_validate_json(path.read_text())
        inputs.append({'symbol':snapshot.instrument.trading_symbol,'snapshot_id':snapshot.snapshot_id,'sha256':sha256(path.read_bytes()).hexdigest(),
                       'frames':[{'timeframe':f.timeframe.value,'bars':len(f.confirmed_candles),'adjustment':f.source.adjustment_mode.value if f.source else None,'quality_flags':f.quality_flags} for f in snapshot.timeframes]})
        for frame in snapshot.timeframes:
            source_bars[(snapshot.instrument.trading_symbol,frame.timeframe.value)]=frame.confirmed_candles
            e,o=compare_frame(frame,snapshot.instrument.instrument_id,snapshot.instrument.trading_symbol)
            events.extend(e);observations.extend(o)
            print(f'{snapshot.instrument.trading_symbol} {frame.timeframe.value}: {len(o)} observations, {len(e)} distinct evaluations',flush=True)
    grouped={}
    for segment in ['DEVELOPMENT','VALIDATION','HOLDOUT']:
        grouped[segment]={}
        for tf in ['M','W','D','1H','15m','ALL']:
            grouped[segment][tf]={m:summarize([e for e in events if e['segment']==segment and e['model']==m and (tf=='ALL' or e['timeframe']==tf)],
                                               [o for o in observations if o['segment']==segment and o['model']==m and (tf=='ALL' or o['timeframe']==tf)]) for m in MODELS}
    raw_holdout={m:summarize([e for e in events if e['segment']=='HOLDOUT' and e['model']==m and e['source_adjustment']=='RAW'],
                             [o for o in observations if o['segment']=='HOLDOUT' and o['model']==m and o['timeframe'] in ['1H','15m']]) for m in MODELS}
    gates=[]
    for tf in ['M','W','D','1H','15m']:
        for model in MODELS:
            completed=[e for e in events if e['timeframe']==tf and e['model']==model and e['segment']=='HOLDOUT' and e['touch'] is not None and not e['outcome'].startswith('CENSORED')]
            gates.append({'timeframe':tf,'model':model,'completed_touches':len(completed),'stocks':len({e['symbol'] for e in completed}),
                          'sample_gate_passed':len(completed)>=30 and len({e['symbol'] for e in completed})>=3})
    sensitivity={}
    for threshold in [.5,1,1.5]:
        for horizon in [5,10,20]:
            rows=[]
            for e in events:
                if e['segment']!='HOLDOUT':continue
                bars=source_bars[(e['symbol'],e['timeframe'])]
                outcome=evaluate(bars,e['issued'],Level(**e['zone']),e['atr'],e['segment_end'],reaction_window=horizon,reaction_atr=threshold)
                rows.append({**e,**outcome})
            sensitivity[f'reaction_{threshold}ATR_horizon_{horizon}']={m:summarize([e for e in rows if e['model']==m],[]) for m in MODELS}
    payload={'protocol':{'version':'offline-sr-comparison-1.1','stride':5,'warmup_minimum_bars':60,'segments':'Chronological 60/20/20; full prefix for context, outcomes cannot cross segment ends',
                'nearby_distance_atr':3,'touch_window_bars':20,'reaction_window_bars':10,'reaction':'later close >=1 causal mean-TR beyond favourable band edge',
                'failure':'close >.15 causal mean-TR past adverse band edge','touch_bar_favourable_move':'excluded','gap_through':'separate, not a touch',
                'deduplication':'one first evaluation per exact level/role/segment; later observations do not get repeated attempts',
                'width_sensitivity':'HL line and optional +/-0.1 causal mean-TR band adapter separately reported',
                'minimum_evidence_gate':'No replacement without >=30 completed holdout touches per model per required timeframe, >=3 contributing stocks, verified adjustment/session basis and external excerpt parity.',
                'scope':'S/R reaction study only, no fills, P&L, transaction costs, trading win rate or full indicator parity'},
             'source_sha256':sha256(args.pine_source.read_bytes()).hexdigest(),'study_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),'inputs':inputs,'summary':grouped,
             'raw_intraday_holdout':raw_holdout,'evidence_gates':gates,'sensitivity':sensitivity,
             'external_excerpt_parity':'NOT_VERIFIED','adjustment_session_verification':'INCOMPLETE',
             'decision':'DO_NOT_REPLACE_YET' if any(not g['sample_gate_passed'] for g in gates) or any(f['adjustment']=='UNKNOWN' for x in inputs for f in x['frames']) else 'EXTERNAL_PARITY_REQUIRED','limitations':['Five pre-existing stocks only, not a new independent universe; no external replication yet.',
             'Daily/Weekly/Monthly adjustment basis marked UNKNOWN in source snapshots; intraday RAW does not prove all corporate-action/session equivalence.',
             'Guardeer source contains several different level generators; only named excerpts/adapters evaluated.',
             'HL50 trailing extremes update as new bars arrive; every assessment freezes the observed value, never final-chart values.',
             'Descriptive Wilson intervals treat events independently; overlapping windows/correlated stocks invalidate inferential confidence claims.',
             'Monthly history is too short for robust out-of-sample evaluation. Fixed thresholds were not tuned on reported results.']}
    (args.output_dir/'comparison.json').write_text(json.dumps(payload,indent=2))
    (args.output_dir/'events.json').write_text(json.dumps(events,indent=2))
    (args.output_dir/'observations.json').write_text(json.dumps(observations,indent=2))
    print(json.dumps({'holdout':grouped['HOLDOUT']['ALL'],'decision':payload['decision']},indent=2))


if __name__=='__main__':main()
