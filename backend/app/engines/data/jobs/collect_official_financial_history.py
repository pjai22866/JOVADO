"""Archive required NSE financial XBRL only. Never approve or import raw facts.

Public website result indexes are evidence, not inferred document URLs. One
preferred reporting basis per issuer, newest filing per period, no PDF crawl.
Original bytes, typed XBRL attributes, contexts and revisions remain recoverable.
"""
import argparse
import csv
import fcntl
import gzip
import hashlib
import io
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET

import requests

from app.engines.research.financial_history import archive_root, safe_symbol

INDEX_URL = 'https://www.nseindia.com/api/corporates-financial-results'
INTEGRATED_URL = 'https://www.nseindia.com/api/integrated-filing-results'
PAGE = 'https://www.nseindia.com/companies-listing/corporate-filings-financial-results'
MAX_INDEX = 40 * 1024 * 1024
MAX_XML = 8 * 1024 * 1024
XBRL = '{http://www.xbrl.org/2003/instance}'


class IdentityReview(ValueError):
    pass


class DataReview(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    tmp.replace(path)


def iso(value):
    for fmt in ('%d-%b-%Y', '%Y-%m-%d', '%d-%b-%Y %H:%M:%S'):
        try:
            return datetime.strptime(value.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError('Unrecognised filing date')


def timestamp(value):
    if not value or value == '-':
        return ''
    for fmt in ('%d-%b-%Y %H:%M:%S', '%d-%b-%Y %H:%M'):
        try:
            return datetime.strptime(value, fmt).isoformat()
        except ValueError:
            pass
    raise ValueError('Unrecognised publication date')


def allowed(url, *, index=False):
    p = urlparse(url)
    return (p.scheme == 'https' and p.hostname == ('www.nseindia.com' if index else 'nsearchives.nseindia.com')
            and p.port in (None, 443) and not p.username and not p.password
            and (index or p.path.startswith('/corporate/xbrl/') and p.path.lower().endswith('.xml')))


def fetch(session, url, maximum, *, params=None, index=False):
    for _ in range(4):
        if not allowed(url, index=index):
            raise ValueError('Source URL outside official financial archive scope')
        response = session.get(url, params=params, timeout=(10, 25), allow_redirects=False, stream=True)
        if response.is_redirect:
            url = urljoin(response.url, response.headers['Location'])
            response.close()
            params = None
            continue
        try:
            response.raise_for_status()
            raw = bytearray()
            for chunk in response.iter_content(256 * 1024):
                raw.extend(chunk)
                if len(raw) > maximum:
                    raise ValueError('Source exceeds archive size bound')
            return bytes(raw), response.url
        finally:
            response.close()
    raise ValueError('Too many redirects')


def integrated(raw, route):
    for original in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
        r = {k.strip(): v.strip() for k, v in original.items() if k and v is not None}
        if not r.get('SYMBOL'):
            continue
        yield {'symbol': r['SYMBOL'], 'company': r['COMPANY NAME'], 'period': iso(r['QUARTER END DATE']),
               'basis': r['CONSOLIDATED / STANDALONE'].upper(), 'frequency': 'INTEGRATED',
               'published': max(timestamp(r.get('BROADCAST DATE/TIME')), timestamp(r.get('REVISED DATE/TIME'))),
               'url': r.get('XBRL', ''), 'route': route, 'original': r}


def legacy(raw, route):
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError('Expected NSE result index list')
    for r in data:
        if not r.get('symbol') or not r.get('toDate'):
            continue
        basis = {'NON-CONSOLIDATED': 'STANDALONE'}.get(str(r.get('consolidated', '')).upper(), str(r.get('consolidated', '')).upper())
        yield {'symbol': r['symbol'], 'company': r.get('companyName'), 'period': iso(r['toDate']),
               'basis': basis, 'frequency': r.get('period', '').upper(), 'published': timestamp(r.get('broadCastDate')),
               'url': r.get('xbrl') or '', 'route': route, 'original': r}


def plan(rows, inventory, today):
    """Latest revision first, then a single preferred issuer basis; no source mixing."""
    universe = {r['symbol']: r for r in inventory}
    eligible = {s for s,r in universe.items() if r['action_group'] not in {'IDENTITY_REVIEW', 'INSTRUMENT_TYPE_REVIEW'}}
    grouped = defaultdict(list)
    for r in rows:
        if r['symbol'] in eligible and r['basis'] in {'CONSOLIDATED', 'STANDALONE'} and r['period'] <= today.isoformat():
            grouped[r['symbol']].append(r)
    from app.engines.research.financial_comparisons import quarter_ends
    from calendar import monthrange
    m = (today.month-1)//3*3
    y = today.year
    if m == 0:
        y, m = y-1, 12
    targets = set(quarter_ends(date(y,m,monthrange(y,m)[1]).isoformat(),count=20))
    selected, coverage = [], []
    for symbol, item in universe.items():
        all_rows = grouped[symbol]
        basis = 'CONSOLIDATED' if any(r['basis']=='CONSOLIDATED' for r in all_rows) else 'STANDALONE'
        basis_rows = [r for r in all_rows if r['basis']==basis]
        # Annual fiscal ends are actual exchange annual results, never presumed March.
        annual = sorted({r['period'] for r in basis_rows if r['frequency']=='ANNUAL'},reverse=True)[:6]
        latest = {}
        for r in basis_rows:
            if r['period'] not in targets and r['period'] not in annual:
                continue
            key = (r['period'], 'ANNUAL' if r['frequency']=='ANNUAL' else 'INTERIM')
            if key not in latest or (r['published'],r['url']) > (latest[key]['published'],latest[key]['url']):
                latest[key] = r
        chosen = list(latest.values())
        # Same file referenced in Annual and Quarter indexes downloads once.
        by_url = {r['url']:r for r in sorted(chosen,key=lambda r:r['frequency']=='ANNUAL') if allowed(r['url'])}
        selected.extend(by_url.values())
        coverage.append({'symbol':symbol,'preferred_basis':basis if all_rows else None,
                         'instrument_review':item['action_group'] in {'IDENTITY_REVIEW','INSTRUMENT_TYPE_REVIEW'},
                         'target_quarters':sorted(targets),'annual_index_periods':annual,
                         'annual_period_target':6,'structured_files_planned':len(by_url),
                         'quarters_without_selected_filing':sorted(targets-{r['period'] for r in chosen if allowed(r['url'])}),
                         'filings_without_xml':sum(not allowed(r['url']) for r in chosen),
                         'note':'Filing references are not reviewed metric coverage. Annual comparative columns can extend history.'})
    return sorted(selected,key=lambda r:(r['symbol'],r['period'],r['basis'])), coverage


def parse_xbrl(raw, symbol):
    if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise ValueError('External/entity declarations are not accepted')
    root = ET.fromstring(raw)
    if root.tag != XBRL+'xbrl':
        raise ValueError('Expected an XBRL instance, not HTML or a PDF')
    symbols = {(x.text or '').strip().upper() for x in root if x.tag.rsplit('}',1)[-1]=='Symbol'}
    if symbols != {symbol}:
        raise IdentityReview(f'XBRL company symbol review: expected {symbol}, observed {sorted(symbols)}')
    contexts, units, facts = {}, {}, []
    for node in root:
        if node.tag == XBRL+'context':
            contexts[node.attrib['id']] = ET.tostring(node,encoding='unicode')
        elif node.tag == XBRL+'unit':
            units[node.attrib['id']] = ET.tostring(node,encoding='unicode')
        elif 'contextRef' in node.attrib:
            facts.append({'concept':node.tag,'attributes':dict(node.attrib),'text':''.join(node.itertext())})
    if not contexts or not facts:
        raise DataReview('No recognised financial XBRL contexts/facts; original preserved for schema review')
    return {'symbol':symbol,'contexts':contexts,'units':units,'facts':facts,
            'review_status':'NOT_REVIEWED','normalised_statement_import':False,
            'note':'Raw source facts and unit/period attributes only; no units, EPS comparability or quarterly sums inferred.'}


def connect(root):
    db = sqlite3.connect(root/'official-structured.sqlite3')
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('''CREATE TABLE IF NOT EXISTS documents (
        key TEXT PRIMARY KEY, symbol TEXT, period TEXT, basis TEXT, published TEXT,
        url TEXT, metadata TEXT, state TEXT DEFAULT 'QUEUED', sha256 TEXT, artifact_path TEXT,
        facts_path TEXT, bytes INTEGER, reason TEXT, attempted_at TEXT, downloaded_at TEXT)''')
    return db


def enqueue(db, rows):
    for r in rows:
        key = digest(f"{r['symbol']}:{r['url']}".encode())
        old=db.execute('SELECT published,artifact_path FROM documents WHERE key=?',(key,)).fetchone()
        if old and r['published']>old[0]:
            # Publishers normally give revisions new URLs, but a changed index
            # timestamp at the same URL must not leave old bytes looking current.
            if old[1]:
                revision_key=digest(f"{key}:publication:{old[0]}".encode())
                db.execute('''INSERT OR IGNORE INTO documents
                    SELECT ?,symbol,period,basis,published,url,metadata,state,sha256,artifact_path,
                           facts_path,bytes,reason,attempted_at,downloaded_at FROM documents WHERE key=?''',(revision_key,key))
            db.execute('''UPDATE documents SET period=?,basis=?,published=?,metadata=?,state='QUEUED',
                          sha256=NULL,artifact_path=NULL,facts_path=NULL,bytes=NULL,reason='Newer index publication at same URL',
                          attempted_at=NULL,downloaded_at=NULL WHERE key=?''',(r['period'],r['basis'],r['published'],json.dumps(r),key))
        db.execute('''INSERT OR IGNORE INTO documents(key,symbol,period,basis,published,url,metadata)
                      VALUES(?,?,?,?,?,?,?)''',(key,r['symbol'],r['period'],r['basis'],r['published'],r['url'],json.dumps(r)))
    db.commit()


def archive_raw(root, symbol, raw):
    sha=digest(raw)
    relative=Path(safe_symbol(symbol))/'structured'/f'{sha}.xml.gz'
    target=root/relative
    target.parent.mkdir(parents=True,exist_ok=True)
    if not target.exists():
        tmp=target.with_suffix('.part');tmp.write_bytes(gzip.compress(raw,mtime=0));tmp.replace(target)
    return sha,relative


def collect(db, root, session, *, limit, delay, max_seconds):
    start, count, failures = time.monotonic(), 0, 0
    # Older revisions remain archived. Only current plan keys are eligible for this run.
    keys = set(json.loads((root/'required-structured-manifest.json').read_text())['keys'])
    for key, symbol, url, state, sha, saved in db.execute('SELECT key,symbol,url,state,sha256,artifact_path FROM documents ORDER BY symbol,period DESC').fetchall():
        if key not in keys:
            continue
        if state=='DOWNLOADED':
            p = (root/saved).resolve()
            if p.is_relative_to(root.resolve()) and p.is_file() and digest(gzip.decompress(p.read_bytes()))==sha:
                continue
            db.execute("UPDATE documents SET state='QUEUED',reason='Saved file missing or checksum changed' WHERE key=?",(key,))
            state='QUEUED'
        if state!='QUEUED' or count>=limit or time.monotonic()-start>=max_seconds:
            continue
        attempted = now()
        state, reason = 'DOWNLOADED', None
        try:
            raw, resolved = fetch(session,url,MAX_XML)
            try:
                parsed = parse_xbrl(raw,symbol)
            except (IdentityReview,DataReview) as exc:
                # Exchange indexes can use the new symbol while the original
                # historical filing retains the old one. Preserve evidence once,
                # but never silently accept an unverified alias or import it.
                sha,original=archive_raw(root,symbol,raw)
                review_state='IDENTITY_REVIEW' if isinstance(exc,IdentityReview) else 'DATA_REVIEW'
                db.execute('''UPDATE documents SET state=?,sha256=?,artifact_path=?,bytes=?,reason=?,attempted_at=? WHERE key=?''',
                           (review_state,sha,str(original),len(raw),str(exc),attempted,key))
                db.commit();count+=1;failures=0
                print(json.dumps({'processed':count,'symbol':symbol,'state':review_state,'reason':str(exc)}),flush=True)
                time.sleep(delay)
                continue
            sha,original=archive_raw(root,symbol,raw)
            base = Path(safe_symbol(symbol))/'structured'
            facts = base/f'{sha}.facts.json.gz'
            (root/base).mkdir(parents=True,exist_ok=True)
            for target,content in [(root/facts,json.dumps(parsed,ensure_ascii=False).encode())]:
                if not target.exists():
                    tmp = target.with_suffix('.part')
                    tmp.write_bytes(gzip.compress(content,mtime=0))
                    tmp.replace(target)
            db.execute('''UPDATE documents SET state='DOWNLOADED',sha256=?,artifact_path=?,facts_path=?,bytes=?,reason=NULL,
                          attempted_at=?,downloaded_at=? WHERE key=?''',(sha,str(original),str(facts),len(raw),attempted,now(),key))
            failures=0
        except requests.HTTPError as exc:
            state = 'BLOCKED' if exc.response.status_code in {401,403,429} else 'SOURCE_UNAVAILABLE'
            reason = f'HTTP {exc.response.status_code}; no bypass or automatic retry'
            # Missing individual documents are not an exchange-wide outage.
            failures = failures+1 if exc.response.status_code>=500 else 0
        except (requests.RequestException,ValueError,ET.ParseError,OSError) as exc:
            state, reason = 'RETRY_REVIEW',f'{type(exc).__name__}: {str(exc)[:180]}'
            failures+=1
        if state!='DOWNLOADED':
            db.execute('UPDATE documents SET state=?,reason=?,attempted_at=? WHERE key=?',(state,reason,attempted,key))
        db.commit()
        count+=1
        if count%25==0 or state!='DOWNLOADED':
            print(json.dumps({'processed':count,'symbol':symbol,'state':state,'reason':reason}),flush=True)
            status(db,root)
        if state=='BLOCKED' or failures>=3:
            break
        time.sleep(delay)
    return count


def status(db,root):
    states = dict(db.execute('SELECT state,count(*) FROM documents GROUP BY state').fetchall())
    result={'checked_at':now(),'states':states,'downloaded_symbols':db.execute("SELECT count(DISTINCT symbol) FROM documents WHERE state='DOWNLOADED'").fetchone()[0],
            'original_uncompressed_bytes':db.execute("SELECT coalesce(sum(bytes),0) FROM documents WHERE state='DOWNLOADED'").fetchone()[0],
            'numerically_reviewed':False,'pdfs_downloaded_by_this_job':0}
    write_json(root/'official-structured-status.json',result)
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--inventory',type=Path,required=True)
    ap.add_argument('--integrated-csv',type=Path)
    ap.add_argument('--discover',action='store_true')
    ap.add_argument('--download',action='store_true')
    ap.add_argument('--limit',type=int,default=100000)
    ap.add_argument('--max-seconds',type=int,default=86400)
    ap.add_argument('--delay-seconds',type=float,default=1)
    args=ap.parse_args()
    if args.limit<1 or args.max_seconds<1 or not math.isfinite(args.delay_seconds) or args.delay_seconds<0:
        ap.error('Positive limits and nonnegative finite delay required')
    root=archive_root();root.mkdir(parents=True,exist_ok=True)
    with (root/'official-structured.lock').open('a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print('ALREADY_RUNNING');return
        db=connect(root)
        session=requests.Session()
        session.headers.update({'User-Agent':'Mozilla/5.0','Accept':'application/json,text/csv,application/xml,text/xml,*/*','Referer':PAGE})
        if args.discover:
            today=date.today(); indexes=root/'structured-indexes';indexes.mkdir(exist_ok=True)
            rows, logs=[],[]
            def index(label,url,params,parser,provided=None):
                record={'label':label,'url':url,'params':params,'checked_at':now()}
                try:
                    cache=indexes/f'{label}.json'
                    if cache.exists():
                        existing=json.loads(cache.read_text())
                        # Reuse only today's indexes; later discovery must see late/revised filings too.
                        if existing['checked_at'][:10]==today.isoformat():
                            raw=gzip.decompress((indexes/existing['artifact']).read_bytes())
                            if digest(raw)!=existing['sha256']:raise ValueError('Index checksum mismatch')
                            rows.extend(parser(raw,label));logs.append(existing);return
                    if provided:
                        raw=provided.read_bytes();resolved=url
                    else:
                        raw,resolved=fetch(session,url,MAX_INDEX,params=params,index=True)
                    parsed=list(parser(raw,label))
                    sha=digest(raw);file=f'{sha}.source.gz';(indexes/file).write_bytes(gzip.compress(raw,mtime=0))
                    record.update(state='SAVED',sha256=sha,artifact=file,rows=len(parsed),resolved_url=resolved)
                    write_json(cache,record);rows.extend(parsed)
                except (requests.RequestException,ValueError,KeyError) as exc:
                    record.update(state='SOURCE_REVIEW',reason=f'{type(exc).__name__}: {str(exc)[:180]}')
                logs.append(record);write_json(root/'structured-index-status.json',logs)
                print(json.dumps(record),flush=True);time.sleep(args.delay_seconds)
            for market in ('equities','sme'):
                index('integrated-'+market,INTEGRATED_URL,{'index':market,'type':'Integrated Filing- Financials','csv':'true'},integrated,
                      args.integrated_csv if market=='equities' else None)
                for year in range(2021,today.year+1):
                    for freq in (('Quarterly','Annual') if market=='equities' else ('Half-Yearly','Annual')):
                        index(f'legacy-{market}-{freq}-{year}',INDEX_URL,{'index':market,'period':freq,
                            'from_date':f'01-01-{year}','to_date':min(date(year,12,31),today).strftime('%d-%m-%Y')},legacy)
            selected,coverage=plan(rows,json.loads(args.inventory.read_text()),today)
            enqueue(db,selected)
            keys=[digest(f"{r['symbol']}:{r['url']}".encode()) for r in selected]
            write_json(root/'required-structured-manifest.json',{'created_at':now(),'policy':'Consolidated preferred per issuer; standalone only when no consolidated index history. Six available annual ends and twenty quarter targets. Latest revision per period. No PDFs.','keys':keys,'selected_files':len(keys),'symbols':len({r['symbol'] for r in selected}),'index_failures':sum(r.get('state')!='SAVED' for r in logs)})
            write_json(root/'structured-period-coverage.json',coverage)
            write_json(root/'structured-index-status.json',logs)
        if args.download:
            collect(db,root,session,limit=args.limit,delay=args.delay_seconds,max_seconds=args.max_seconds)
        print(json.dumps(status(db,root),indent=2),flush=True)


if __name__=='__main__':
    main()
