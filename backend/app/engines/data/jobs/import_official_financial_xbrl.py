"""Map saved official instances; --apply persists supported reported statements.

Read-only by default. Never downloads, approves EPS adjustments, or releases
identity/schema holds. A durable local ledger and DB provenance make resume
idempotent. No values from BSE inline HTML are treated as plain XBRL instances.
"""
import argparse
import csv
import fcntl
import gzip
import hashlib
import json
import sqlite3
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

from app.db.base import engine
from app.engines.research.financial_history import archive_root, save_capture
from app.engines.research.official_financial_xbrl import normalize_instance, VERSION, FilingReview, X


def bse_metadata(raw, metadata, match, symbol):
    if len(raw)>8*1024*1024 or b'<!ENTITY' in raw.upper() or b'<!DOCTYPE' in raw.upper():raise FilingReview('Unsupported BSE XML declaration/size')
    try:tree=ET.fromstring(raw)
    except ET.ParseError as exc:raise FilingReview('BSE original is not well-formed plain XML') from exc
    if tree.tag!=X+'xbrl':raise FilingReview('BSE inline-XBRL format/scale requires separate transformation review')
    if match.get('ID')!=symbol or str(metadata['original'].get('Scrip_cd'))!=str(match.get('scripcode')):
        raise FilingReview('BSE archive search/index identity mismatch')
    ends={(node.text or '').strip() for node in tree if node.tag.rsplit('}',1)[-1]=='DateOfEndOfReportingPeriod' and node.get('contextRef')=='OneD'}
    for context in tree.findall(X+'context'):
        if context.get('id')=='OneD':
            end=context.findtext(X+'period/'+X+'endDate')
            if end:ends.add(end)
    if len(ends)!=1:raise FilingReview('BSE current reporting dates are missing or contradictory')
    original=dict(metadata['original'])
    if 'INDAS' in metadata['url'].upper() or 'IND_AS' in metadata['url'].upper():original['indAs']='Ind-AS'
    return {**metadata,'original':original,'symbol':symbol,'exchange':'BSE','scrip_code':str(match['scripcode']),
            'period':next(iter(ends)),'published':original.get('Fld_CreateDate')}


def run(root, master_path, *, apply=False, limit=100000, max_seconds=86400, symbols=None, exchange='NSE',retry_review=False):
    root=Path(root).resolve();master_raw=Path(master_path).read_bytes()
    master_rows=list(csv.DictReader(master_raw.decode('utf-8-sig').splitlines()))
    master={row['SYMBOL'].strip(): row[' ISIN NUMBER'].strip() for row in master_rows}
    if len(master)<1000 or len(master)!=len(master_rows):
        raise ValueError('Official security master needs review')
    source=sqlite3.connect(f'file:{root / ("official-structured.sqlite3" if exchange=='NSE' else "official-bse.sqlite3")}?mode=ro',uri=True)
    source.row_factory=sqlite3.Row
    keys=set(json.loads((root/'required-structured-manifest.json').read_text())['keys']) if exchange=='NSE' else None
    database=root/('official-normalization.sqlite3' if apply else 'official-normalization-dry-run.sqlite3')
    ledger=sqlite3.connect(database);ledger.execute('PRAGMA journal_mode=WAL')
    ledger.execute('''CREATE TABLE IF NOT EXISTS documents(document_key TEXT,sha256 TEXT,version TEXT,symbol TEXT,state TEXT,
        reason TEXT,sections TEXT,checked_at TEXT,PRIMARY KEY(document_key,sha256,version))''')
    started=time.monotonic();processed=0
    order='symbol,published,period' if exchange=='NSE' else 'symbol,url'
    # A raw collector's schema hold is not an identity approval or a permanent
    # exclusion. Re-evaluate its archived bytes through the same strict mapper;
    # unsupported inline/JSON formats and identity mismatches still fail closed.
    for row in source.execute("SELECT * FROM documents WHERE state IN ('DOWNLOADED','DATA_REVIEW') ORDER BY "+order):
        if (keys is not None and row['key'] not in keys) or (symbols and row['symbol'] not in symbols):continue
        if processed>=limit or time.monotonic()-started>max_seconds:break
        old=ledger.execute('SELECT state FROM documents WHERE document_key=? AND sha256=? AND version=?',(row['key'],row['sha256'],VERSION)).fetchone()
        if old and (old[0] in {'IMPORTED','MAPPED'} or old[0]=='REVIEW' and not retry_review):continue
        state,reason,sections='REVIEW',None,{}
        try:
            path=(root/row['artifact_path']).resolve()
            if not path.is_relative_to(root):raise ValueError('Invalid archive path')
            raw=gzip.decompress(path.read_bytes())
            if hashlib.sha256(raw).hexdigest()!=row['sha256']:raise ValueError('Original checksum mismatch')
            metadata=json.loads(row['metadata'])
            expected_isin=master.get(row['symbol'])
            if exchange=='BSE':
                issuer=source.execute('SELECT metadata FROM issuers WHERE symbol=?',(row['symbol'],)).fetchone()
                if not issuer or not issuer[0]:raise FilingReview('Archived BSE issuer search identity is unavailable')
                match=json.loads(issuer[0]).get('identity',{})
                metadata=bse_metadata(raw,metadata,match,row['symbol'])
                if expected_isin and expected_isin!=match.get('ISIN'):raise FilingReview('Current NSE and archived BSE identity disagree')
                expected_isin=expected_isin or match.get('ISIN')
            if not expected_isin:raise ValueError('Symbol missing from current official equity master')
            payload=normalize_instance(raw,metadata,expected_isin=expected_isin,checksum=row['sha256'])
            payload.update(structured_document_key=row['key'],identity_master_sha256=hashlib.sha256(master_raw).hexdigest())
            sections={key:len(value['periods']) for key,value in payload['statements'].items()}
            withheld_periods=sum(bool(meta.get('withheld_metrics')) for section in payload['statements'].values() for meta in section.get('period_metadata',{}).values())
            if withheld_periods or payload.get('withheld_contexts'):
                reason=f'Partial supported import: {len(payload.get("withheld_contexts",[]))} conflicting context groups and {withheld_periods} statement periods with withheld profit/EPS inputs'
            if apply:
                with engine.connect() as conn:
                    exists=conn.execute(text("""SELECT EXISTS(SELECT 1 FROM india.financial_source_captures WHERE
                        symbol=:symbol AND payload->>'structured_document_key'=:key AND payload->>'report_sha256'=:sha
                        AND payload->>'normalization_version'=:version)"""),{'symbol':row['symbol'],'key':row['key'],'sha':row['sha256'],'version':VERSION}).scalar()
                if not exists:save_capture(payload,basis=payload['basis'],return_history=False)
                state='IMPORTED'
            else:state='MAPPED'
        except Exception as exc:
            state='ERROR' if not isinstance(exc,(ValueError,OSError)) else 'REVIEW'
            reason=f'{type(exc).__name__}: {str(exc)[:240]}'
        at=datetime.now(timezone.utc).isoformat()
        ledger.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?,?,?,?)',(row['key'],row['sha256'],VERSION,row['symbol'],state,reason,json.dumps(sections),at));ledger.commit();processed+=1
        if processed%100==0 or state=='ERROR':print(json.dumps({'processed':processed,'symbol':row['symbol'],'state':state,'reason':reason}),flush=True)
        if state=='ERROR':break  # Database/runtime failures are not issuer data gaps.
    rows=ledger.execute('SELECT state,count(*) FROM documents WHERE version=? GROUP BY state',(VERSION,)).fetchall()
    report={'checked_at':datetime.now(timezone.utc).isoformat(),'version':VERSION,'apply':apply,'processed_this_run':processed,
        'states':dict(rows),'mapped_symbols':ledger.execute("SELECT count(DISTINCT symbol) FROM documents WHERE state in ('MAPPED','IMPORTED') AND version=?",(VERSION,)).fetchone()[0],
        'files_with_withheld_inputs':ledger.execute("SELECT count(*) FROM documents WHERE version=? AND state in ('MAPPED','IMPORTED') AND reason LIKE 'Partial supported import:%'",(VERSION,)).fetchone()[0],
        'top_review_reasons':ledger.execute("SELECT reason,count(*) FROM documents WHERE state in ('REVIEW','ERROR') AND version=? GROUP BY reason ORDER BY count(*) DESC LIMIT 12",(VERSION,)).fetchall(),
        'selected_exchange':exchange,'scope':'Supported NSE/BSE plain-XBRL company totals only; explicit units, identity, basis and dates. No EPS/share comparability approval; no aliases or inline-XBRL transforms.'}
    path=root/('official-normalization-status.json' if apply else 'official-normalization-dry-run-status.json')
    path.write_text(json.dumps(report,indent=2));ledger.close();source.close();return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--master',required=True,type=Path)
    parser.add_argument('--apply',action='store_true');parser.add_argument('--symbols');parser.add_argument('--limit',type=int,default=100000);parser.add_argument('--max-seconds',type=int,default=86400)
    parser.add_argument('--exchange',choices=['NSE','BSE'],default='NSE')
    parser.add_argument('--retry-review',action='store_true',help='Explicitly re-evaluate held files after a mapping fix; imported files remain idempotent.')
    parser.add_argument('--wait-for-downloads',action='store_true',help='One final import after the current NSE download worker stops; bounded by max-seconds.')
    parser.add_argument('--backup',action='store_true',help='After import, create a verified local evidence backup including the normalization ledger.')
    args=parser.parse_args()
    if args.limit<1 or args.max_seconds<1:parser.error('Positive limits required')
    root=archive_root()
    deadline=time.monotonic()+args.max_seconds
    if args.wait_for_downloads:
        # This is one-shot pipeline follow-through, not a recurring scheduler.
        while time.monotonic()<deadline:
            active=False
            with (root/'official-structured.lock').open('a') as lock:
                try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:active=True
            if not active:break
            time.sleep(min(30,max(0,deadline-time.monotonic())))
        if time.monotonic()>=deadline:
            print('WAIT_LIMIT_REACHED; saved downloads and prior imports retained');return
    with (root/'official-normalization.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:print('ALREADY_RUNNING');return
        report=run(root,args.master,apply=args.apply,limit=args.limit,max_seconds=max(1,deadline-time.monotonic()),symbols=set(args.symbols.upper().split(',')) if args.symbols else None,exchange=args.exchange,retry_review=args.retry_review)
        if args.backup and args.apply and not report['states'].get('ERROR'):
            from app.engines.data.jobs.finalize_financial_collection import backup
            report['backup']=backup(root)
            (root/'official-normalization-status.json').write_text(json.dumps(report,indent=2))
        print(json.dumps(report,indent=2))


if __name__=='__main__':main()
