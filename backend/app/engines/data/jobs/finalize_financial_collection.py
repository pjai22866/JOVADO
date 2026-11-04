"""Verify and locally back up a completed/paused original-data collection run.

One-shot follow-through for the current downloads, not a recurring schedule.
This never labels raw downloaded facts as reviewed Financials module coverage.
"""
import argparse
from contextlib import ExitStack
import fcntl
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import zipfile

from app.engines.research.financial_history import archive_root
from app.engines.data.jobs.collect_official_financial_history import now,write_json


def audit(root):
    result={'checked_at':now(),'stores':{},'checked_original_files':0,'failures':[],
            'financial_calculation_readiness':'NOT_CERTIFIED_BY_RAW_DOWNLOAD',
            'all_stock_period_official_coverage':'NOT_VERIFIED'}
    for filename,kind in [('official-structured.sqlite3','NSE'),('official-bse.sqlite3','BSE')]:
        if not (root/filename).exists():continue
        db=sqlite3.connect(f'file:{root/filename}?mode=ro',uri=True)
        states=dict(db.execute('SELECT state,count(*) FROM documents GROUP BY state').fetchall())
        result['stores'][kind]={'states':states,'queued':states.get('QUEUED',0)}
        for key,state,sha,relative,facts in db.execute('SELECT key,state,sha256,artifact_path,facts_path FROM documents WHERE artifact_path IS NOT NULL'):
            try:
                p=(root/relative).resolve()
                if not p.is_relative_to(root.resolve()):raise ValueError('Invalid archive-relative path')
                raw=gzip.decompress(p.read_bytes())
                if hashlib.sha256(raw).hexdigest()!=sha:raise ValueError('Original checksum mismatch')
                if state=='DOWNLOADED':
                    fp=(root/facts).resolve() if facts else None
                    if not fp or not fp.is_relative_to(root.resolve()):raise ValueError('Invalid facts path')
                    parsed=json.loads(gzip.decompress(fp.read_bytes()))
                    if parsed.get('review_status')!='NOT_REVIEWED' or parsed.get('normalised_statement_import') is not False:
                        raise ValueError('Raw archive incorrectly labelled reviewed/imported')
                result['checked_original_files']+=1
            except (OSError,EOFError,ValueError,TypeError) as exc:
                result['failures'].append({'store':kind,'key':key,'reason':str(exc)[:150]})
        db.close()
    result['selected_downloads_still_queued']=sum(r['queued'] for r in result['stores'].values())
    result['checks_passed']=not result['failures']
    return result


def backup(root):
    destination=root/'backups';destination.mkdir(exist_ok=True)
    stamp=now().replace(':','').replace('+','_')
    target=destination/f'financial-evidence-{stamp}.zip'
    temporary=target.with_suffix('.part')
    with tempfile.TemporaryDirectory(prefix='financial-snapshot-') as tmp:
        snapshots=[]
        for filename in ('official-structured.sqlite3','official-bse.sqlite3','official-normalization.sqlite3'):
            if not (root/filename).is_file():continue
            source=sqlite3.connect(f'file:{root/filename}?mode=ro',uri=True)
            snap=Path(tmp)/filename;dest=sqlite3.connect(snap);source.backup(dest);dest.close();source.close();snapshots.append(snap)
        with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as out:
            for p in root.rglob('*'):
                if not p.is_file() or p.is_symlink():continue
                relative=p.relative_to(root)
                if relative.parts[0] in {'backups','download-runs'} or p.suffix not in {'.gz','.pdf','.xlsx','.xls','.csv','.json','.snapshot','.html','.js'}:continue
                out.write(p,str(relative))
            for p in snapshots:out.write(p,p.name)
        with zipfile.ZipFile(temporary) as check:
            if check.testzip() is not None:raise ValueError('Backup ZIP CRC verification failed')
    temporary.replace(target)
    with target.open('rb') as source:sha=hashlib.file_digest(source,'sha256').hexdigest()
    return {'path':str(target),'bytes':target.stat().st_size,'sha256':sha,'zip_crc_verified':True,
            'scope':'Local file evidence and consistent SQLite snapshots. Not an off-device backup or a PostgreSQL restore test.'}


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--wait',action='store_true');ap.add_argument('--backup',action='store_true');ap.add_argument('--max-wait-seconds',type=int,default=100000);args=ap.parse_args()
    root=archive_root();started=time.monotonic()
    while True:
        with ExitStack() as locks:
            try:
                for name in ('official-structured.lock','official-bse.lock','official-details.lock','official-json.lock'):
                    f=locks.enter_context((root/name).open('a'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                if not args.wait or time.monotonic()-started>args.max_wait_seconds:
                    print('COLLECTION_STILL_RUNNING');return
            else:
                report=audit(root)
                write_json(root/'official-collection-final-audit.json',report)
                if args.backup and report['checks_passed']:
                    report['backup']=backup(root);write_json(root/'official-collection-final-audit.json',report)
                print(json.dumps(report,indent=2));return
        time.sleep(30)


if __name__=='__main__':main()
