"""Audit canonical saved official statements and export explicit remaining gaps.

Reads only existing source/statement stores. Never fetches, changes instrument
identities, approves EPS adjustments, or resets a held download.
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from app.engines.research.financial_history import archive_root, load_preferred_history
from app.engines.research.official_financial_xbrl import VERSION


def review_rows(root):
    root=Path(root)
    with sqlite3.connect(f'file:{root/"official-normalization.sqlite3"}?mode=ro',uri=True) as db:
        processed_states=dict(db.execute('SELECT document_key,state FROM documents WHERE version=?',(VERSION,)))
        processed=set(processed_states)
    source_urls={};exchanges={}
    for filename,exchange in [('official-structured.sqlite3','NSE'),('official-bse.sqlite3','BSE')]:
        with sqlite3.connect(f'file:{root/filename}?mode=ro',uri=True) as db:
            db.row_factory=sqlite3.Row
            for key,url in db.execute('SELECT key,url FROM documents'):
                source_urls[key]=url;exchanges[key]=exchange
            for row in db.execute("SELECT * FROM documents WHERE state IN ('IDENTITY_REVIEW','DATA_REVIEW','SOURCE_UNAVAILABLE')"):
                if row['state']=='DATA_REVIEW' and processed_states.get(row['key'])=='IMPORTED':
                    continue  # Raw schema hold was resolved by the strict mapper; partial metric holds are exported below.
                yield {'symbol':row['symbol'],'stage':exchange+' original','state':row['state'],'reason':row['reason'],'source_url':row['url'],'document_key':row['key']}
            if exchange=='BSE':
                for row in db.execute("SELECT * FROM documents WHERE state='DOWNLOADED'"):
                    if row['key'] in processed:continue
                    yield {'symbol':row['symbol'],'stage':'BSE statement mapping','state':'STATEMENT_MAPPING_NOT_RUN',
                           'reason':'Original archived; statement mapping has not been evaluated.',
                           'source_url':row['url'],'document_key':row['key']}
    with sqlite3.connect(f'file:{root/"official-normalization.sqlite3"}?mode=ro',uri=True) as db:
        db.row_factory=sqlite3.Row
        for row in db.execute("SELECT * FROM documents WHERE version=? AND (state IN ('REVIEW','ERROR') OR reason IS NOT NULL)",(VERSION,)):
            yield {'symbol':row['symbol'],'stage':exchanges.get(row['document_key'],'NSE')+' statement mapping','state':row['state'],'reason':row['reason'],
                   'source_url':source_urls.get(row['document_key'],''),'document_key':row['document_key']}


def classify(symbol, etfs, data):
    if symbol in etfs:return 'COMPANY_STATEMENTS_NOT_APPLICABLE_OFFICIAL_ETF'
    if not data or not str(data.get('source','')).startswith(('NSE official structured · ','BSE official structured · ')):return 'NO_SUPPORTED_OFFICIAL_STATEMENTS'
    return 'OFFICIAL_HISTORY_'+data['history_coverage']['status']


def atomic_json(path, payload):
    temporary=path.with_suffix('.part');temporary.write_text(json.dumps(payload,indent=2));temporary.replace(path)


def write_csv(path, rows, fields):
    temporary=path.with_suffix('.part')
    with temporary.open('w',newline='',encoding='utf-8-sig') as out:
        writer=csv.DictWriter(out,fieldnames=fields,extrasaction='ignore');writer.writeheader()
        for row in rows:
            writer.writerow({key:("'"+value if isinstance(value,str) and value.startswith(('=','+','-','@','\t','\r')) else value) for key,value in row.items()})
    temporary.replace(path)


def run(root, inventory_path, etf_path):
    root=Path(root);inventory=json.loads(Path(inventory_path).read_text())
    if not isinstance(inventory,list) or not inventory or len({item['symbol'] for item in inventory})!=len(inventory):raise ValueError('Unique dated instrument inventory required')
    etfs={row['Symbol'].strip() for row in csv.DictReader(Path(etf_path).read_text().splitlines())}
    if (root/'verification-2026-10-30/official-symbol-changes.csv').is_file():
        from app.engines.data.jobs.complete_financial_downloads import renamed_instruments
        etfs.update(renamed_instruments(root,datetime.now(timezone.utc).date(),etfs))
    reviews=list(review_rows(root));by_symbol=defaultdict(list)
    for row in reviews:by_symbol[row['symbol']].append(row)
    instruments=[];exports=[];counts=Counter();stream_states=Counter()
    for index,item in enumerate(inventory):
        symbol=item['symbol'];data=load_preferred_history(symbol) if symbol not in etfs else None
        state=classify(symbol,etfs,data);counts[state]+=1
        record={'symbol':symbol,'name':item['name'],'status':state,'review_records':len(by_symbol[symbol])}
        export={**record,'source':'','basis':'','currency':'','annual_income_periods':0,'annual_balance_periods':0,'annual_cash_periods':0,
                'quarterly_income_periods':0,'missing_targets':'','incomplete_metrics':'','review_reasons':' | '.join(sorted({r['state']+': '+str(r['reason'] or '') for r in by_symbol[symbol]}))}
        if state.startswith('OFFICIAL_HISTORY_'):
            record.update(source=data['source'],basis=data['basis'],currency=data['currency'],coverage=data['history_coverage'])
            export.update(source=data['source'],basis=data['basis'],currency=data['currency'])
            gaps=[];missing=[]
            for section,coverage in data['history_coverage']['streams'].items():
                stream_states[section+':'+coverage['status']]+=1
                if section+'_periods' in export:export[section+'_periods']=coverage['observed_periods']
                gaps.extend(section+':'+period for period in coverage['missing_periods'])
                missing.extend(section+':'+row['period']+':'+','.join(row['metrics']) for row in coverage['incomplete_metrics'])
            export.update(missing_targets=' | '.join(gaps),incomplete_metrics=' | '.join(missing))
        instruments.append(record);exports.append(export)
        if index%500==0:print(json.dumps({'checked_instruments':index}),flush=True)
    report={'checked_at':datetime.now(timezone.utc).isoformat(),'mapping_version':VERSION,'universe':len(instruments),'states':dict(counts),
            'stream_states':dict(stream_states),'review_records':len(reviews),'review_states':dict(Counter(row['state'] for row in reviews)),
            'scope':'Saved target-period and key-metric coverage only. Not EPS split/bonus comparability, share-count approval, independent audit certification, or complete issuer universe coverage.',
            'instruments':instruments}
    write_csv(root/'official-financial-coverage.csv',exports,list(exports[0]))
    write_csv(root/'official-financial-review-files.csv',reviews,['symbol','stage','state','reason','source_url','document_key'])
    atomic_json(root/'official-coverage-audit.json',report)
    return {key:value for key,value in report.items() if key!='instruments'}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--inventory',required=True,type=Path);parser.add_argument('--etfs',required=True,type=Path)
    args=parser.parse_args();print(json.dumps(run(archive_root(),args.inventory,args.etfs),indent=2))


if __name__=='__main__':main()
