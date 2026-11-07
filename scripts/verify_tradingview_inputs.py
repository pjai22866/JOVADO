"""Strict read-only comparison of a TradingView CSV with frozen JOVADO inputs.

No chart scraping, price correction, subscription or indicator parity claim.
CSV time is the candle OPEN (Unix seconds or timezone-aware ISO). Decimal OHLC
and exact numeric volume are required for comparisons; rounded K/M volume is
not accepted. Missing volume remains explicitly unverified.
"""
import argparse,csv,hashlib,json
from datetime import UTC,datetime
from decimal import Decimal,InvalidOperation
from pathlib import Path


def timestamp(value):
    try:
        result=datetime.fromtimestamp(float(value),tz=UTC)
    except (ValueError,OverflowError,OSError):
        result=datetime.fromisoformat(value.replace('Z','+00:00'))
    if result.tzinfo is None:raise ValueError('Reference timestamps must include an explicit timezone')
    return result.astimezone(UTC).isoformat()


def read_reference(path):
    rows={}
    with path.open(newline='') as handle:
        for raw in csv.DictReader(handle):
            raw={k.strip().lower():v.strip() for k,v in raw.items() if k}
            time=timestamp(raw['time'])
            if time in rows:raise ValueError('Duplicate reference timestamp')
            row={k:Decimal(raw[k]) for k in ['open','high','low','close']}
            if not all(v.is_finite() and v>0 for v in row.values()):raise ValueError('Finite positive OHLC required')
            if row['high']<max(row.values()) or row['low']>min(row.values()):raise ValueError('Invalid OHLC range')
            vol=raw.get('volume','')
            row['volume']=Decimal(vol) if vol else None
            if row['volume'] is not None and (not row['volume'].is_finite() or row['volume']<0):raise ValueError('Exact nonnegative volume required')
            rows[time]=row
    if not rows:raise ValueError('Reference CSV is empty')
    return rows


def compare(snapshot, timeframe, reference):
    frame=next(f for f in snapshot['timeframes'] if f['timeframe']==timeframe)
    canonical={timestamp(c['start_at']):c for c in frame['confirmed_candles']}
    comparisons=[];volume_checked=0;volume_differences=0
    for time,r in sorted(reference.items()):
        c=canonical.get(time)
        if c is None:
            comparisons.append({'time':time,'status':'MISSING_CANONICAL_BAR'});continue
        differences={k:str(r[k]-Decimal(str(c[k]))) for k in ['open','high','low','close'] if r[k]!=Decimal(str(c[k]))}
        volume=None
        if r['volume'] is not None and c.get('volume') is not None:
            volume_checked+=1;volume=str(r['volume']-Decimal(str(c['volume'])))
            volume_differences+=r['volume']!=Decimal(str(c['volume']))
        comparisons.append({'time':time,'status':'INPUT_MISMATCH' if differences else 'OHLC_MATCH','price_differences':differences,'volume_difference':volume})
    mismatched=sum(x['status']=='INPUT_MISMATCH' for x in comparisons)
    missing=sum(x['status']=='MISSING_CANONICAL_BAR' for x in comparisons)
    return {'status':'INPUT_MISMATCH' if mismatched or missing or volume_differences else 'MATCHED_OBSERVATIONS_ONLY',
        'symbol':snapshot['instrument']['trading_symbol'],'timeframe':timeframe,'snapshot_id':snapshot['snapshot_id'],
        'reference_bars':len(reference),'canonical_bars':len(canonical),'ohlc_matching_bars':sum(x['status']=='OHLC_MATCH' for x in comparisons),
        'ohlc_mismatching_bars':mismatched,'missing_canonical_bars':missing,'exact_volume_bars_checked':volume_checked,
        'volume_mismatching_bars':volume_differences,'complete_input_coverage':set(reference)==set(canonical),
        'tradingview_indicator_parity':'NOT_VERIFIED',
        'note':'Only supplied timestamped observations are compared. Matching inputs alone does not certify indicator revision/settings, warm-up, live feed, adjustment/session equivalence or trade performance.',
        'rows':comparisons}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--snapshot',required=True,type=Path);p.add_argument('--reference-csv',required=True,type=Path)
    p.add_argument('--timeframe',required=True,choices=['M','W','D','1H','15m']);p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    if args.output.resolve() in {args.snapshot.resolve(),args.reference_csv.resolve()}:p.error('Output must not overwrite source evidence')
    try:result=compare(json.loads(args.snapshot.read_text()),args.timeframe,read_reference(args.reference_csv))
    except (ValueError,KeyError,InvalidOperation) as e:p.error(str(e))
    result.update(snapshot_sha256=hashlib.sha256(args.snapshot.read_bytes()).hexdigest(),reference_sha256=hashlib.sha256(args.reference_csv.read_bytes()).hexdigest())
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='rows'},indent=2))
    if result['status']=='INPUT_MISMATCH':raise SystemExit(2)


if __name__=='__main__':main()
