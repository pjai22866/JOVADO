"""Resume original issuer-report downloads; never import unreviewed numbers.

Uses public issuer pages, their year-selection form and the PDF-list endpoint
used by HDFC Bank's own UI. No authentication, paywall or access-block bypass.
"""
import argparse
from collections import Counter
from datetime import UTC, datetime
import fcntl
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from app.engines.research.financial_history import archive_root
from app.engines.data.jobs.import_financial_report import archive_document

REGISTRY = {
    'J&KBANK': {'hosts': {'www.jkb.bank.in','jkb.bank.in'},
                'pages': ['https://jkb.bank.in/Investor/financial-information/financial-results'],
                'seeds': ['https://www.jkb.bank.in/sites/default/files/2025-04/Financials_08022022_17022022.pdf']},
    'TCS': {'hosts': {'www.tcs.com', 'www.ar.tcs.com'}, 'pages': ['https://www.tcs.com/investor-relations/financial-statements'],
            'seeds': ['https://www.ar.tcs.com/files/TCS_Annual_Report_2025-26.pdf',
                      'https://www.tcs.com/content/dam/tcs/pdf/discover-tcs/investor-relations/tcs-data-sheet/TCS-Data-Sheet-Q2FY27.xlsx']},
    'LT': {'hosts': {'investors.larsentoubro.com'}, 'pages': [
        'https://investors.larsentoubro.com/Quarterly-Results-Archives.aspx',
        'https://investors.larsentoubro.com/Annual-Reports-Archives.aspx']},
    'HDFCBANK': {'hosts': {'www.hdfc.bank.in'}, 'pages': [
        'https://www.hdfc.bank.in/about-us/investor-relations/financial-results',
        'https://www.hdfc.bank.in/about-us/investor-relations/annual-reports']},
    'INFY': {'hosts': {'www.infosys.com'}, 'pages': ['https://www.infosys.com/investors/reports-filings/annual-report/']},
}
MAX_DOCUMENT = 64 * 1024 * 1024


def now():
    return datetime.now(UTC).isoformat()


def allowed(symbol, url):
    parsed = urlparse(url)
    return (parsed.scheme == 'https' and parsed.hostname in REGISTRY[symbol]['hosts']
            and parsed.port in (None, 443) and not parsed.username and not parsed.password)


def fetch(session, symbol, url, *, data=None):
    """Check every redirect before following it; do not chase third-party links."""
    for _ in range(6):
        if not allowed(symbol, url):
            raise ValueError('URL is outside the registered official issuer hosts')
        method = session.post if data is not None else session.get
        response = method(url, **({'data': data} if data is not None else {}),
                          timeout=(10, 45), allow_redirects=False, stream=True)
        if response.is_redirect:
            url = urljoin(url, response.headers['Location'])
            response.close()
            data = None
            continue
        response.raise_for_status()
        return response
    raise ValueError('Too many redirects')


def body(response, maximum):
    try:
        size = 0
        chunks = []
        for chunk in response.iter_content(1024 * 256):
            size += len(chunk)
            if size > maximum:
                raise ValueError('Source file exceeds the configured size limit')
            chunks.append(chunk)
        return b''.join(chunks)
    finally:
        response.close()


def document_links(html, page, symbol):
    soup = BeautifulSoup(html, 'html.parser')
    links = {}
    for a in soup.select('a'):
        urls = [a.get('href', '')] + re.findall(r"fnDownloadpdf\(['\"]([^'\"]+)", a.get('onclick', ''))
        for relative in urls:
            url = urljoin(page, relative)
            lower = url.lower()
            if symbol == 'HDFCBANK' and not any(word in lower for word in ('financial-results', 'annual-report', 'annual_report')):
                continue
            if symbol == 'INFY' and '/investors/' not in lower:
                continue
            if allowed(symbol, url) and re.search(r'\.(pdf|xlsx?|csv)$', urlparse(url).path, re.I):
                links[url] = a.get('aria-label') or a.get_text(' ', strip=True) or Path(urlparse(url).path).name
    return links


def relevant(url, minimum_fy):
    years = [int(n) for n in re.findall(r'20\d{2}', url)]
    return not years or max(years) >= minimum_fy - 1


class Ledger:
    def __init__(self, root=None):
        self.root = root or archive_root()
        self.path = self.root / 'official-downloads.json'
        self.root.mkdir(parents=True, exist_ok=True)
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {'version': 1, 'documents': {}, 'discovery': {}}

    def save(self):
        self.data['updated_at'] = now()
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.data, indent=2, sort_keys=True) + '\n')
        temporary.replace(self.path)

    def add(self, symbol, url, source_page, title=''):
        if not allowed(symbol, url):
            return
        key = hashlib.sha256(f'{symbol}:{url}'.encode()).hexdigest()
        self.data['documents'].setdefault(key, {'symbol': symbol, 'url': url, 'source_page': source_page,
            'title': title, 'state': 'QUEUED', 'discovered_at': now(), 'review_status': 'NOT_REVIEWED'})

    def discovery(self, symbol, url, html=None, reason=None, selection=None):
        key = hashlib.sha256(f'{symbol}:{url}:{selection}'.encode()).hexdigest()
        record = {'symbol': symbol, 'url': url, 'selection': selection, 'checked_at': now(),
                  'state': 'DISCOVERED' if html is not None else 'BLOCKED_OR_UNAVAILABLE', 'reason': reason}
        if html is not None:
            digest = hashlib.sha256(html).hexdigest()
            extension = '.json' if '.json' in urlparse(url).path else '.html'
            path = Path(symbol) / 'discovery' / f'{digest}{extension}'
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(html)
            record.update(sha256=digest, artifact_path=str(path))
        self.data['discovery'][key] = record
        self.save()


def discover(ledger, symbols, minimum_fy, delay=1):
    session = requests.Session()
    for symbol in symbols:
        config = REGISTRY[symbol]
        for url in config.get('seeds', []):
            ledger.add(symbol, url, config['pages'][0], 'Issuer financial source; period/basis review pending')
        for page in config['pages']:
            try:
                html = body(fetch(session, symbol, page), 8 * 1024 * 1024)
                ledger.discovery(symbol, page, html)
                for url, title in document_links(html, page, symbol).items():
                    if relevant(url, minimum_fy):
                        ledger.add(symbol, url, page, title)
                soup = BeautifulSoup(html, 'html.parser')
                if symbol == 'LT':
                    select = soup.find('select', {'name': 'ddlDtYr'})
                    for option in select.select('option') if select else []:
                        year = option.get('value', '')
                        if not re.fullmatch(r'FY20\d{2}', year) or int(year[2:]) < minimum_fy or option.has_attr('selected'):
                            continue
                        form = {e['name']: e.get('value', '') for e in soup.select('input[name]')}
                        form['ddlDtYr'] = year
                        time.sleep(delay)
                        result = body(fetch(session, symbol, page, data=form), 8 * 1024 * 1024)
                        ledger.discovery(symbol, page, result, selection=year)
                        for url, title in document_links(result, page, symbol).items():
                            ledger.add(symbol, url, page, f'{year} · {title}')
                if symbol == 'HDFCBANK':
                    for element in soup.select('.investor-selector[rootPath]'):
                        root = element.get('rootpath', '')
                        year = re.search(r'/(20\d{2})-(20\d{2})$', root)
                        if not year or int(year[2]) < minimum_fy:
                            continue
                        api = 'https://www.hdfc.bank.in/content/hdfcbankpws/api/pdfreport.json' + root
                        time.sleep(delay)
                        raw = body(fetch(session, symbol, api), 8 * 1024 * 1024)
                        ledger.discovery(symbol, api, raw, selection='Public website PDF list')
                        for entry in json.loads(raw).get('response', []):
                            url = urljoin(page, entry.get('pdfUrl', ''))
                            title = entry.get('pdfTitle', '')
                            if urlparse(url).path.lower().endswith('.pdf') and any(w in title.lower() for w in ('financial result', 'key parameter', 'earnings presentation', 'annual report')):
                                ledger.add(symbol, url, api, title)
                ledger.save()
            except (requests.RequestException, ValueError, KeyError) as exc:
                ledger.discovery(symbol, page, reason=f'{type(exc).__name__}: {str(exc)[:160]}')
        ledger.save()


def download(ledger, symbols, limit, delay=1, max_seconds=1800):
    session = requests.Session()
    started, processed = time.monotonic(), 0
    for item in ledger.data['documents'].values():
        if item['symbol'] not in symbols:
            continue
        if item['state'] == 'DOWNLOADED':
            target = (ledger.root / item.get('artifact_path', '')).resolve()
            valid = target.is_relative_to(ledger.root.resolve()) and target.is_file()
            if valid:
                valid = hashlib.sha256(target.read_bytes()).hexdigest() == item.get('sha256')
            if valid:
                continue
            item.update(state='QUEUED', reason='Saved file missing or checksum mismatch; download required')
        if item['state'] != 'QUEUED':
            continue
        if processed >= limit or time.monotonic() - started >= max_seconds:
            break
        symbol, url = item['symbol'], item['url']
        item['attempted_at'] = now()
        try:
            content = body(fetch(session, symbol, url), MAX_DOCUMENT)
            suffix = Path(urlparse(url).path).suffix.lower()
            if suffix == '.pdf' and not content.startswith(b'%PDF-'):
                raise ValueError('Expected a PDF; source returned another file type')
            if suffix == '.xlsx' and not content.startswith(b'PK\x03\x04'):
                raise ValueError('Expected an XLSX container')
            if suffix == '.xls' and not content.startswith(bytes.fromhex('d0cf11e0a1b11ae1')):
                raise ValueError('Expected an XLS workbook container')
            if suffix not in {'.pdf', '.xlsx', '.xls', '.csv'}:
                raise ValueError('Unsupported source document type')
            digest = hashlib.sha256(content).hexdigest()
            path = Path(symbol) / ('reports' if suffix == '.pdf' else 'source-files') / f'{digest}{suffix}'
            target = ledger.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                temporary = target.with_suffix(suffix + '.part')
                temporary.write_bytes(content)
                temporary.replace(target)
            if suffix == '.pdf':
                archive_document(symbol, target, url, 'Original issuer document downloaded; numerical extraction, period/basis and EPS review pending.')
            item.update(state='DOWNLOADED', sha256=digest, bytes=len(content), artifact_path=str(path), downloaded_at=now(), reason=None)
        except requests.HTTPError as exc:
            code = exc.response.status_code
            item.update(state='BLOCKED' if code in {401, 403, 429} else 'UNAVAILABLE', reason=f'HTTP {code}; no automatic retry or access bypass')
            if code == 429:
                ledger.save()
                break
        except (requests.RequestException, ValueError, OSError) as exc:
            item.update(state='RETRY_REVIEW', reason=f'{type(exc).__name__}: {str(exc)[:160]}')
        ledger.save()
        processed += 1
        print(json.dumps({'symbol': symbol, 'state': item['state'], 'title': item.get('title')}), flush=True)
        time.sleep(delay)
    return processed


def summary(ledger):
    return {'updated_at': ledger.data.get('updated_at'), 'documents': dict(Counter(i['state'] for i in ledger.data['documents'].values())),
            'by_symbol': {symbol: dict(Counter(i['state'] for i in ledger.data['documents'].values() if i['symbol'] == symbol)) for symbol in REGISTRY},
            'bytes_downloaded': sum(i.get('bytes', 0) for i in ledger.data['documents'].values() if i['state'] == 'DOWNLOADED'),
            'note': 'Downloaded original files are NOT numerically reviewed or imported. This registered issuer pilot is separate from the full NSE provider queue.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--symbols', default='TCS,LT,HDFCBANK,INFY')
    parser.add_argument('--discover', action='store_true')
    parser.add_argument('--download', action='store_true')
    parser.add_argument('--min-fy', type=int, default=2021)
    parser.add_argument('--limit', type=int, default=250)
    parser.add_argument('--delay-seconds', type=float, default=1)
    parser.add_argument('--max-seconds', type=int, default=3600)
    args = parser.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(',') if s.strip()]
    if not symbols or any(s not in REGISTRY for s in symbols):
        parser.error('Select registered issuer symbols: ' + ', '.join(REGISTRY))
    if args.delay_seconds < 0 or args.limit < 1 or args.max_seconds < 1:
        parser.error('Positive limits and nonnegative delay required')
    ledger = Ledger()
    with (ledger.root / 'official-downloads.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({'state': 'ALREADY_RUNNING'}))
            return
        # Read after taking the lock so a preceding writer cannot be overwritten.
        ledger = Ledger()
        if args.discover:
            discover(ledger, symbols, args.min_fy, args.delay_seconds)
        if args.download:
            download(ledger, symbols, args.limit, args.delay_seconds, args.max_seconds)
        print(json.dumps(summary(ledger), indent=2))


if __name__ == '__main__':
    main()
