"""Collect official inline-XBRL for inventory gaps, with exact BSE identity.

No PDF downloads, ticker/name guessing or numerical statement imports. The
BSE index is a limited discovery window, not proof of full historical coverage.
"""
import argparse
import fcntl
import gzip
import json
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
import requests

from app.engines.research.financial_history import archive_root, safe_symbol
from app.engines.data.jobs.collect_official_financial_history import digest, now, write_json

SEARCH='https://api.bseindia.com/MSource/1D/SmartSearchListScrip.aspx'
INDEX='https://api.bseindia.com/BseIndiaAPI/api/Corp_FinanceResult_ng_new/w'


def allowed(url):
    p=urlparse(url)
    return (p.scheme=='https' and p.port in (None,443) and not p.username and not p.password and
            (p.hostname=='api.bseindia.com' and p.path in {urlparse(SEARCH).path,urlparse(INDEX).path}
             or p.hostname=='www.bseindia.com' and p.path.startswith('/XBRLFILES/') and p.path.lower().endswith(('.html','.htm','.xml'))))


def fetch(session,url,params=None):
    for _ in range(4):
        if not allowed(url):raise ValueError('Outside registered BSE financial source scope')
        r=session.get(url,params=params,timeout=(10,25),allow_redirects=False,stream=True)
        if r.is_redirect:
            url=urljoin(r.url,r.headers['Location']);params=None;r.close();continue
        try:
            r.raise_for_status();raw=bytearray()
            for part in r.iter_content(256*1024):
                raw.extend(part)
                if len(raw)>8*1024*1024:raise ValueError('BSE source exceeds size bound')
            return bytes(raw),r.url
        finally:r.close()
    raise ValueError('Too many redirects')


def identity(records,symbol):
    hits=[r for r in records if str(r.get('ID','')).upper()==symbol and str(r.get('scripcode','')).isdigit() and re.fullmatch(r'IN[A-Z0-9]{10}',str(r.get('ISIN','')))]
    unique={(str(r['scripcode']),r['ISIN']):r for r in hits}
    if len(unique)!=1:raise ValueError('Exact BSE ticker/code/ISIN match unavailable or ambiguous')
    return next(iter(unique.values()))


def report_links(records,match):
    code=str(match['scripcode'])
    relevant=[r for r in records if str(r.get('Scrip_cd',''))==code]
    cons=any(r.get('Consol_XMLName') for r in relevant)
    found={}
    for r in relevant:
        # Old inactive issuers can return filings outside the collection window.
        if str(r.get('Fld_CreateDate',''))[:4].isdigit() and int(r['Fld_CreateDate'][:4])<2021:continue
        name=r.get('Consol_XMLName') if cons else r.get('XMLName')
        if not name:continue
        url=urljoin('https://www.bseindia.com/XBRLFILES/',name)
        if allowed(url):found[url]={'url':url,'basis':'CONSOLIDATED' if cons else 'STANDALONE','original':r}
    return list(found.values())


def parse(raw,match):
    if b'<!ENTITY' in raw.upper() or b'<!DOCTYPE' in raw.upper() and b'<!DOCTYPE HTML' not in raw.upper():
        raise ValueError('Unsupported entity/document declaration')
    soup=BeautifulSoup(raw,'html.parser')
    nodes=soup.find_all(lambda x:x.name and x.name.lower().split(':')[-1] in ('nonfraction','nonnumeric','fraction'))
    if nodes:
        facts=[{'concept':n.get('name'),'attributes':dict(n.attrs),'text':n.get_text()} for n in nodes]
        contexts=[str(x) for x in soup.find_all(lambda x:x.name and x.name.lower().split(':')[-1] in ('context','unit'))]
    else:
        root=ET.fromstring(raw)
        facts=[{'concept':n.tag.rsplit('}',1)[-1],'attributes':dict(n.attrib),'text':''.join(n.itertext())} for n in root if 'contextRef' in n.attrib]
        contexts=[ET.tostring(n,encoding='unicode') for n in root if n.tag.rsplit('}',1)[-1] in ('context','unit')]
    def values(name):return {f['text'].strip() for f in facts if (f['concept'] or '').split(':')[-1]==name}
    if values('ScripCode')!={str(match['scripcode'])} or values('ISIN')!={match['ISIN']}:
        raise ValueError('Filing BSE code/ISIN does not match exact search identity')
    if not facts or not contexts:raise ValueError('No recognised financial facts/contexts')
    return {'identity':match,'facts':facts,'contexts_and_units':contexts,'reported_nse_symbols':sorted(values('Symbol')),
            'review_status':'NOT_REVIEWED','normalised_statement_import':False}


def archive(root,symbol,raw,kind):
    sha=digest(raw);relative=Path(safe_symbol(symbol))/'bse-structured'/f'{sha}.{kind}.gz';p=root/relative
    p.parent.mkdir(parents=True,exist_ok=True)
    if not p.exists():
        tmp=p.with_suffix('.part');tmp.write_bytes(gzip.compress(raw,mtime=0));tmp.replace(p)
    return sha,str(relative)


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--max-seconds',type=int,default=86400);ap.add_argument('--delay-seconds',type=float,default=1)
    ap.add_argument('--symbols',nargs='+',help='Restrict recovery to exact inventory symbols')
    ap.add_argument('--retry-source-errors',action='store_true',help='Retry transient source errors, never identity or access holds')
    args=ap.parse_args()
    if args.max_seconds<1 or not 0<=args.delay_seconds<=60:ap.error('Positive time bound and delay 0 to 60 required')
    root=archive_root();root.mkdir(parents=True,exist_ok=True)
    with (root/'official-bse.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:print('ALREADY_RUNNING');return
        db=sqlite3.connect(root/'official-bse.sqlite3');db.execute('PRAGMA journal_mode=WAL')
        db.executescript('''CREATE TABLE IF NOT EXISTS issuers(symbol TEXT PRIMARY KEY,state TEXT,metadata TEXT,reason TEXT,checked_at TEXT);
            CREATE TABLE IF NOT EXISTS documents(key TEXT PRIMARY KEY,symbol TEXT,url TEXT,metadata TEXT,state TEXT,
              sha256 TEXT,artifact_path TEXT,facts_path TEXT,reason TEXT,checked_at TEXT);''')
        session=requests.Session();session.headers.update({'User-Agent':'Mozilla/5.0','Referer':'https://www.bseindia.com/'})
        coverage=json.loads((root/'structured-period-coverage.json').read_text())
        candidates=[r['symbol'] for r in coverage if not r['structured_files_planned'] and not r['instrument_review']]
        if args.symbols:
            requested={safe_symbol(symbol) for symbol in args.symbols}
            candidates=[symbol for symbol in candidates if symbol in requested]
        started=time.monotonic();failures=0
        for symbol in candidates:
            if time.monotonic()-started>args.max_seconds:break
            existing=db.execute('SELECT state,metadata FROM issuers WHERE symbol=?',(symbol,)).fetchone()
            if existing and (existing[0] in {'IDENTITY_REVIEW','BLOCKED','NO_STRUCTURED_LINKS'} or existing[0]=='SOURCE_REVIEW' and not args.retry_source_errors):continue
            retained_metadata=existing[1] if existing else None
            try:
                if existing and existing[0]=='ATTEMPTED':
                    previous=json.loads(existing[1]);match,links=previous['identity'],previous['links']
                else:
                    data,url=fetch(session,SEARCH,{'searchString':symbol});archive(root,symbol,data,'search.json')
                    try:match=identity(json.loads(data),symbol)
                    except ValueError as exc:
                        db.execute('INSERT OR REPLACE INTO issuers VALUES(?,?,?,?,?)',(symbol,'IDENTITY_REVIEW',None,str(exc),now()));db.commit();continue
                    time.sleep(args.delay_seconds)
                    raw,url=fetch(session,INDEX,{'SCRIP_CD':str(match['scripcode']),'FlagDur':'7','HFQ':'','ISUBGROUP_CODE':'','segment':'C'})
                    archive(root,symbol,raw,'index.json')
                    links=report_links(json.loads(raw).get('Table',[]),match)
                retained_metadata=json.dumps({'identity':match,'links':links})
                db.execute('INSERT OR REPLACE INTO issuers VALUES(?,?,?,?,?)',(symbol,'SOURCE_REVIEW',retained_metadata,'Collection in progress',now()));db.commit()
                for r in links:
                    if time.monotonic()-started>args.max_seconds:break
                    key=digest(f"{symbol}:{r['url']}".encode());stored=db.execute('SELECT state,sha256,artifact_path FROM documents WHERE key=?',(key,)).fetchone()
                    if stored:
                        state,sha,p=stored
                        if state=='DOWNLOADED' and p and (root/p).is_file() and digest(gzip.decompress((root/p).read_bytes()))==sha:continue
                        if state!='DOWNLOADED' and not (args.retry_source_errors and state=='RETRY_REVIEW'):continue
                    time.sleep(args.delay_seconds)
                    try:original,resolved=fetch(session,r['url'])
                    except (requests.ReadTimeout,requests.ConnectTimeout) as exc:
                        db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?,?,?,?,?,?)',(key,symbol,r['url'],json.dumps(r),'RETRY_REVIEW',None,None,None,f'{type(exc).__name__}: {str(exc)[:180]}',now()));db.commit();continue
                    except requests.HTTPError as exc:
                        if exc.response.status_code in {401,403,429} or exc.response.status_code>=500:raise
                        db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?,?,?,?,?,?)',(key,symbol,r['url'],json.dumps(r),'SOURCE_UNAVAILABLE',None,None,None,f'HTTP {exc.response.status_code}',now()));db.commit();continue
                    sha,p=archive(root,symbol,original,'source')
                    try:
                        facts=parse(original,match);_,fp=archive(root,symbol,json.dumps(facts).encode(),'facts.json');state,reason='DOWNLOADED',None
                    except (ValueError,ET.ParseError) as exc:state,reason,fp='DATA_REVIEW',str(exc),None
                    db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?,?,?,?,?,?)',(key,symbol,r['url'],json.dumps(r),state,sha,p,fp,reason,now()));db.commit()
                pending=db.execute("SELECT count(*) FROM documents WHERE symbol=? AND state='RETRY_REVIEW'",(symbol,)).fetchone()[0]
                state='SOURCE_REVIEW' if pending else 'ATTEMPTED' if links else 'NO_STRUCTURED_LINKS'
                db.execute('INSERT OR REPLACE INTO issuers VALUES(?,?,?,?,?)',(symbol,state,json.dumps({'identity':match,'links':links}),f'{pending} source files remain unavailable after bounded attempt' if pending else None,now()));db.commit();failures=0
                print(json.dumps({'symbol':symbol,'state':state,'selected_files':len(links)}),flush=True)
            except (requests.RequestException,ValueError,OSError) as exc:
                code=exc.response.status_code if isinstance(exc,requests.HTTPError) else None
                state='BLOCKED' if code in {401,403,429} else 'SOURCE_REVIEW'
                db.execute('INSERT OR REPLACE INTO issuers VALUES(?,?,?,?,?)',(symbol,state,retained_metadata,f'{type(exc).__name__}: {str(exc)[:180]}',now()));db.commit();failures+=1
                print(json.dumps({'symbol':symbol,'state':state,'reason':str(exc)[:100]}),flush=True)
                if state=='BLOCKED' or failures>=3:break
            finally:
                write_json(root/'official-bse-status.json',{'checked_at':now(),'candidate_instruments':len(candidates),
                    'issuers':dict(db.execute('SELECT state,count(*) FROM issuers GROUP BY state').fetchall()),
                    'files':dict(db.execute('SELECT state,count(*) FROM documents GROUP BY state').fetchall()),
                    'pdfs_downloaded':0,'numerically_reviewed':False,
                    'scope':'BSE current index window only. Older filing discovery and financial metric completeness remain unverified.'})
                time.sleep(args.delay_seconds)


if __name__=='__main__':main()
