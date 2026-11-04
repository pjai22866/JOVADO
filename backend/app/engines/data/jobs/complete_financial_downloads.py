"""Collect missing official period evidence without repeating archived originals.

Uses actual archived exchange index URLs. Standalone period fallback remains
separate from consolidated reporting. Official rename links are download-only
provenance, never automatic statement aliases or calculation approvals.
"""
import argparse
import csv
from datetime import date,datetime
import fcntl
import gzip
import json
from pathlib import Path
import requests
import time

from app.engines.data.jobs import collect_official_financial_history as source
from app.engines.research.financial_history import archive_root


def cached_rows(root):
    rows=[]
    folder=root/'structured-indexes'
    for path in sorted([*folder.glob('*.json'),*folder.glob('*.snapshot')]):
        record=json.loads(path.read_text())
        if record.get('state')!='SAVED':continue
        raw=gzip.decompress((path.parent/record['artifact']).read_bytes())
        if source.digest(raw)!=record['sha256']:raise ValueError('Index integrity mismatch')
        parser=source.integrated if record['label'].startswith('integrated') else source.legacy
        rows.extend(parser(raw,record['label']))
    return rows


def renamed_instruments(root,today,current_symbols):
    folder=root/'verification-2026-10-30'
    candidates={}
    for row in csv.DictReader((folder/'official-symbol-changes.csv').read_text().splitlines()):
        if datetime.strptime(row['EFFECTIVE DATE'],'%d-%b-%Y').date()<=today:
            candidates.setdefault(row['OLD SYMBOL'].strip(),set()).add((row['NEW SYMBOL'].strip(),row['EFFECTIVE DATE']))
    aliases={old:next(iter(values)) for old,values in candidates.items() if len(values)==1}
    result={}
    for old in aliases:
        current=old;chain=[];seen=set()
        while current in aliases and current not in seen:
            seen.add(current);new,effective=aliases[current];chain.append({'old':current,'new':new,'effective':effective});current=new
        if current in current_symbols and current!=old and current not in seen:result[old]=(current,chain)
    return result


def renamed_equities(root,today,index_symbols=()):
    path=root/'verification-2026-10-30/official-equity-master.csv'
    equities={row['SYMBOL'].strip() for row in csv.DictReader(path.read_text().splitlines())}
    # A current symbol can reach the official filing index before a master
    # snapshot contains it. This remains download provenance, never identity approval.
    equities.update(index_symbols)
    return renamed_instruments(root,today,equities)


def recovery_plan(rows,coverage,documents,*,excluded=(),renames=None):
    excluded=set(excluded);renames=renames or {}
    present={(row['symbol'],row['period']) for row in documents if row.get('artifact_path')}
    bad={row['url'] for row in documents if row['state'] in {'SOURCE_UNAVAILABLE','BLOCKED'}}
    groups={}
    for row in rows:
        if row['basis'] in {'CONSOLIDATED','STANDALONE'} and source.allowed(row['url']):
            groups.setdefault((row['symbol'],row['period']),[]).append(row)
    selected={};unresolved=[]
    for item in coverage:
        requested=item['symbol']
        if requested in excluded:continue
        symbol,chain=renames.get(requested,(requested,[]))
        if item['instrument_review'] and not chain:continue
        for period in sorted(set(item['target_quarters']+item['annual_index_periods'])):
            if (requested,period) in present or (symbol,period) in present:continue
            options=[row for row in groups.get((symbol,period),[]) if row['url'] not in bad]
            options.sort(key=lambda row:(row['basis']==item['preferred_basis'],row['published'],row['frequency']=='ANNUAL',row['url']),reverse=True)
            if not options:
                unresolved.append({'symbol':requested,'archive_symbol':symbol,'period':period,'reason':'No additional usable XML reference in checked official indexes'})
                continue
            row={**options[0],'requested_symbol':requested,'download_reason':'MISSING_PERIOD_SOURCE_EVIDENCE',
                 'preferred_basis':item['preferred_basis'],'rename_evidence':chain,'calculation_alias_approved':False}
            selected[(symbol,row['url'])]=row
    return sorted(selected.values(),key=lambda row:(row['symbol'],row['period'],row['basis'])),unresolved


def refresh_recent(root,session,today,delay):
    """Refresh recent indexes only; retain dated historical snapshots and old bytes."""
    outputs=[];folder=root/'structured-indexes'
    for market in ('equities','sme'):
        jobs=[('integrated-'+market,source.INTEGRATED_URL,{'index':market,'type':'Integrated Filing- Financials','csv':'true'},source.integrated)]
        for frequency in (('Quarterly','Annual') if market=='equities' else ('Half-Yearly','Annual')):
            jobs.append((f'legacy-{market}-{frequency}-{today.year}',source.INDEX_URL,{'index':market,'period':frequency,'from_date':f'01-01-{today.year}','to_date':today.strftime('%d-%m-%Y')},source.legacy))
        for label,url,params,parser in jobs:
            try:
                raw,resolved=source.fetch(session,url,source.MAX_INDEX,params=params,index=True)
                parsed=list(parser(raw,label));sha=source.digest(raw);artifact=sha+'.source.gz'
                (folder/artifact).write_bytes(gzip.compress(raw,mtime=0))
                result={'label':label,'url':url,'params':params,'checked_at':source.now(),'state':'SAVED','sha256':sha,'artifact':artifact,'rows':len(parsed),'resolved_url':resolved}
                old=folder/(label+'.json')
                if old.exists():
                    previous=json.loads(old.read_text());source.write_json(folder/(label+'-'+previous['sha256'][:12]+'.snapshot'),previous)
                source.write_json(old,result);outputs.append(result)
            except (requests.RequestException,ValueError,KeyError) as exc:
                result={'label':label,'state':'SOURCE_REVIEW','reason':f'{type(exc).__name__}: {str(exc)[:160]}','checked_at':source.now()};outputs.append(result)
                source.write_json(root/'recent-discovery-recovery-status.json',outputs)
                # Do not loop through more endpoints after a source refusal/outage.
                return outputs
            source.write_json(root/'recent-discovery-recovery-status.json',outputs);time.sleep(delay)
    return outputs


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--download',action='store_true');parser.add_argument('--refresh-recent',action='store_true')
    parser.add_argument('--delay-seconds',type=float,default=0.5);parser.add_argument('--max-seconds',type=int,default=10800);parser.add_argument('--limit',type=int,default=5000)
    args=parser.parse_args()
    if not 0.25<=args.delay_seconds<=60 or args.max_seconds<1 or args.limit<1:parser.error('Bounded positive limits and a 0.25–60 second delay required')
    root=archive_root();today=date.today()
    with (root/'official-structured.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:print('ALREADY_RUNNING');return
        db=source.connect(root);db.row_factory=__import__('sqlite3').Row
        session=requests.Session();session.headers.update({'User-Agent':'Mozilla/5.0','Accept':'application/json,text/csv,application/xml,text/xml,*/*','Referer':source.PAGE})
        if args.refresh_recent:refresh_recent(root,session,today,args.delay_seconds)
        coverage=json.loads((root/'structured-period-coverage.json').read_text())
        excluded={row['Symbol'] for row in csv.DictReader((root/'verification-2026-10-30/official-etf-list.csv').read_text().splitlines())}
        excluded.update(renamed_instruments(root,today,excluded))
        rows=cached_rows(root)
        selected,unresolved=recovery_plan(rows,coverage,[dict(row) for row in db.execute('SELECT * FROM documents')],excluded=excluded,
                                          renames=renamed_equities(root,today,{r['symbol'] for r in rows if source.allowed(r['url'])}))
        report={'created_at':source.now(),'selected_files':len(selected),'symbols':len({row['symbol'] for row in selected}),'unresolved_target_references':len(unresolved),
                'policy':'Missing period originals only. Official index references; separate reporting bases. Renamed issuer archives never approve calculation aliases.',
                'selected':selected,'unresolved':unresolved}
        source.write_json(root/'missing-original-download-plan.json',report);print(json.dumps({k:v for k,v in report.items() if k not in ('selected','unresolved')}),flush=True)
        if args.download:
            source.write_json(root/'recovery-plans'/(datetime.now().strftime('%Y%m%dT%H%M%S%f')+'.json'),report)
            manifest_path=root/'required-structured-manifest.json';manifest=json.loads(manifest_path.read_text())
            source.write_json(root/('required-manifest-before-recovery-'+datetime.now().strftime('%Y%m%dT%H%M%S%f')+'.json'),manifest)
            source.enqueue(db,selected)
            manifest['keys']=sorted(set(manifest['keys'])|{source.digest(f"{row['symbol']}:{row['url']}".encode()) for row in selected})
            manifest.update(selected_files=len(manifest['keys']),recovery_created_at=source.now(),recovery_policy=report['policy'])
            source.write_json(manifest_path,manifest);source.status(db,root)
            source.collect(db,root,session,limit=args.limit,delay=args.delay_seconds,max_seconds=args.max_seconds)
        print(json.dumps(source.status(db,root),indent=2),flush=True)


if __name__=='__main__':main()
