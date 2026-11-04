"""Recover missing originals through the NSE public financial-details endpoint.

Parameter mapping follows showFRPopup in the archived official corporate-filings
page script. Raw JSON stays review-only: units and historical identity are not
approved by downloading it. No attachment/PDF crawl.
"""
import fcntl
import gzip
import json
from pathlib import Path
import time

import requests

from app.engines.data.jobs import collect_official_financial_history as source
from app.engines.data.jobs.complete_financial_downloads import cached_rows
from app.engines.research.financial_history import archive_root,safe_symbol

ENDPOINT='https://www.nseindia.com/api/corporates-financial-results-data'


def parameters(row):
    o=row.get('original',{})
    if not o.get('seqNumber') or not o.get('params'):return None
    if row['route'].startswith('legacy-sme-'):
        mapping={'symbol':'symbol','audited':'audited','relatingTo':'relatingTo','from_date':'fromDate','to_date':'toDate',
                 'bank':'bank','cumulative':'cumulative','consolidated':'consolidated','indas':'indAs','timestamp':'params','seqNumber':'seqNumber'}
        return {'index':'sme',**{k:o.get(v) for k,v in mapping.items()}}
    return {'index':'equities','params':o['params'],'seq_id':o['seqNumber'],'industry':o.get('industry'),
            'frOldNewFlag':o.get('oldNewFlag'),'ind':o.get('reInd'),'format':o.get('format')}


def check_details(data,period):
    if not isinstance(data,dict) or not any(v for k,v in data.items() if k.startswith('resultsData')):
        raise ValueError('No financial detail rows returned')
    returned=data.get('periodEndDT')
    if returned and source.iso(returned)!=period:raise ValueError('Returned period differs from official index')
    return 'RETURNED_PERIOD_MATCHES_INDEX' if returned else 'RETURNED_PERIOD_UNVERIFIED_INDEX_ONLY'


def main():
    root=archive_root();results=[]
    with (root/'official-json.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:print('ALREADY_RUNNING');return
        db=source.connect(root);db.row_factory=__import__('sqlite3').Row
        docs=[dict(x) for x in db.execute('SELECT * FROM documents')]
        covered={(r['symbol'],r['period']) for r in docs if r.get('artifact_path') or r['state']=='QUEUED'}
        targets={(r['symbol'],r['period']) for r in docs if r['state']=='SOURCE_UNAVAILABLE'}
        coverage=json.loads((root/'structured-period-coverage.json').read_text())
        targets|={(r['symbol'],p) for r in coverage if not r['instrument_review'] for p in r['target_quarters']+r['annual_index_periods']}
        groups={}
        for row in cached_rows(root):
            pair=(row['symbol'],row['period'])
            if pair in targets and pair not in covered and parameters(row):groups.setdefault(pair,[]).append(row)
        session=requests.Session();session.headers.update({'User-Agent':'Mozilla/5.0','Referer':source.PAGE})
        failures=0
        print(json.dumps({'candidate_periods':len(groups)}),flush=True)
        for pair,rows in sorted(groups.items()):
            row=max(rows,key=lambda r:(r['published'],r['basis']=='CONSOLIDATED'));params=parameters(row)
            url=requests.Request('GET',ENDPOINT,params=params).prepare().url
            key=source.digest(f"{row['symbol']}:{url}".encode())
            if db.execute('SELECT 1 FROM documents WHERE key=?',(key,)).fetchone():continue
            result={'symbol':row['symbol'],'period':row['period'],'url':url}
            try:
                raw,resolved=source.fetch(session,ENDPOINT,source.MAX_XML,params=params,index=True)
                data=json.loads(raw)
                period_check=check_details(data,row['period'])
                sha=source.digest(raw);relative=Path(safe_symbol(row['symbol']))/'structured'/f'{sha}.details.json.gz'
                p=root/relative;p.parent.mkdir(parents=True,exist_ok=True)
                if not p.exists():
                    tmp=p.with_suffix('.part');tmp.write_bytes(gzip.compress(raw,mtime=0));tmp.replace(p)
                metadata={**row,'url':url,'format':'NSE_FINANCIAL_DETAILS_JSON','resolved_url':resolved,'request_params':params,
                          'calculation_alias_approved':False,'period_check':period_check,
                          'parameter_mapping_source':'official corporate-filings.js showFRPopup'}
                stamp=source.now()
                db.execute('''INSERT INTO documents(key,symbol,period,basis,published,url,metadata,state,sha256,artifact_path,bytes,reason,attempted_at,downloaded_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(key,row['symbol'],row['period'],row['basis'],row['published'],url,
                    json.dumps(metadata),'DATA_REVIEW',sha,str(relative),len(raw),'Official financial JSON archived; units and identity review pending',stamp,stamp));db.commit()
                result.update(state='ARCHIVED_JSON_ALTERNATIVE',sha256=sha);failures=0
            except (requests.RequestException,ValueError,OSError) as exc:
                failures+=1;result.update(state='SOURCE_REVIEW',reason=f'{type(exc).__name__}: {str(exc)[:180]}')
                if isinstance(exc,requests.HTTPError) and exc.response.status_code in {401,403,429}:failures=3
            results.append(result);source.write_json(root/'official-json-recovery.json',results)
            print(json.dumps(result),flush=True)
            if failures>=3:break
            time.sleep(0.5)
        source.status(db,root)


if __name__=='__main__':main()
