"""Archive explicit official HTML alternatives for missing XML originals only."""
import fcntl
import gzip
import json
from pathlib import Path
import time
from urllib.parse import urljoin,urlparse

import requests

from app.engines.data.jobs import collect_official_financial_history as source
from app.engines.research.financial_history import archive_root,safe_symbol


def allowed(url):
    p=urlparse(url)
    return (p.scheme=='https' and p.hostname=='nsearchives.nseindia.com' and p.port in (None,443)
            and not p.username and not p.password and p.path.startswith('/corporate/ixbrl/')
            and p.path.lower().endswith('.html'))


def fetch(session,url):
    for _ in range(4):
        if not allowed(url):raise ValueError('Outside explicit official iXBRL source scope')
        response=session.get(url,timeout=(10,25),allow_redirects=False,stream=True)
        if response.is_redirect:
            url=urljoin(response.url,response.headers['Location']);response.close();continue
        try:
            response.raise_for_status();raw=bytearray()
            for chunk in response.iter_content(256*1024):
                raw.extend(chunk)
                if len(raw)>source.MAX_XML:raise ValueError('Alternative exceeds archive size bound')
            lower=bytes(raw).lower()
            if b'<html' not in lower or b'<table' not in lower or b'financial' not in lower or b'profit' not in lower:
                raise ValueError('Not an official financial details document')
            return bytes(raw),response.url
        finally:response.close()
    raise ValueError('Too many redirects')


def main():
    root=archive_root();outputs=[]
    with (root/'official-details.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:print('ALREADY_RUNNING');return
        db=source.connect(root);db.row_factory=__import__('sqlite3').Row
        session=requests.Session();session.headers.update({'User-Agent':'Mozilla/5.0','Referer':source.PAGE})
        for original in db.execute("SELECT * FROM documents WHERE state='SOURCE_UNAVAILABLE'").fetchall():
            metadata=json.loads(original['metadata']);url=metadata.get('original',{}).get('DETAILS','')
            if not allowed(url):continue
            key=source.digest(f"{original['symbol']}:{url}".encode())
            if db.execute('SELECT 1 FROM documents WHERE key=?',(key,)).fetchone():continue
            result={'symbol':original['symbol'],'period':original['period'],'url':url}
            try:
                raw,resolved=fetch(session,url);sha=source.digest(raw)
                relative=Path(safe_symbol(original['symbol']))/'structured'/f'{sha}.html.gz'
                p=root/relative;p.parent.mkdir(parents=True,exist_ok=True)
                if not p.exists():
                    tmp=p.with_suffix('.part');tmp.write_bytes(gzip.compress(raw,mtime=0));tmp.replace(p)
                metadata.update(url=url,alternative_to_key=original['key'],format='FINANCIAL_DETAILS_HTML',resolved_url=resolved,
                                calculation_alias_approved=False)
                stamp=source.now()
                db.execute('''INSERT INTO documents(key,symbol,period,basis,published,url,metadata,state,sha256,artifact_path,bytes,reason,attempted_at,downloaded_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(key,original['symbol'],original['period'],original['basis'],original['published'],url,
                    json.dumps(metadata),'DATA_REVIEW',sha,str(relative),len(raw),'Official HTML alternative archived; numerical and identity review pending',stamp,stamp));db.commit()
                result.update(state='ARCHIVED_HTML_ALTERNATIVE',sha256=sha)
            except (requests.RequestException,ValueError,OSError) as exc:
                result.update(state='SOURCE_REVIEW',reason=f'{type(exc).__name__}: {str(exc)[:180]}')
                if isinstance(exc,requests.HTTPError) and exc.response.status_code in {401,403,429}:
                    outputs.append(result);source.write_json(root/'official-details-recovery.json',outputs);break
            outputs.append(result);source.write_json(root/'official-details-recovery.json',outputs)
            print(json.dumps(result),flush=True);time.sleep(0.5)
        source.status(db,root)


if __name__=='__main__':main()
