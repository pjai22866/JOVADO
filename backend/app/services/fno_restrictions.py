"""Dated exchange restrictions; independent of quotes and F&O eligibility.

Public report discovery is bounded and asynchronous. Originals and validated
daily snapshots survive restarts; missing data can never become ban clearance.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import threading
import time
import tempfile
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx

from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar

CATALOG = 'https://www.nseindia.in/api/daily-reports?key=FO'
ARCHIVE = 'https://archives.nseindia.com/archives'
INTERVAL = 900
MAX_BYTES = 2 * 1024 * 1024
_lock = threading.Lock()
_busy = False
_attempted = 0.0
_error = None
_checked_at = None


def archive_root():
    configured = os.getenv('JOVADO_FNO_RESTRICTIONS_DIR')
    return Path(configured).expanduser() if configured else Path.home() / 'Library/Application Support/JOVADO/data-archive/fno-restrictions'


def _date(raw):
    for fmt in ('%d-%b-%Y', '%d-%m-%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(str(raw).strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError('Invalid report date')


def session_dates(now):
    today = now.astimezone(ZoneInfo('Asia/Kolkata')).date()
    calendar = build_nse_capital_market_calendar(today.year)
    # Restrictions describe the current/next scheduled trade date, even after
    # the close. Tomorrow's file never silently replaces today's restrictions.
    target = next(s.trading_date for s in calendar.sessions if s.trading_date >= today)
    if any(today <= pending <= target for pending in calendar.pending_special_session_dates):
        raise ValueError('Special-session calendar requires verification')
    previous = [s.trading_date for s in calendar.sessions if s.trading_date < target]
    if len(previous) < 2:
        raise ValueError('Previous-session calendar coverage unavailable')
    return target, previous[-1], previous[-2]


def parse_ban(raw, expected):
    text = raw.decode('utf-8-sig').strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or len(raw) > MAX_BYTES:
        raise ValueError('Empty or oversized ban file')
    header = re.fullmatch(r'Securities in Ban For Trade Date (\d{2}-[A-Za-z]{3}-\d{4})(?::\s*(NIL)?)?', lines[0], re.I)
    if not header or _date(header[1]) != expected:
        raise ValueError('Ban effective trade date mismatch')
    if header[2]:
        if len(lines) != 1:
            raise ValueError('Conflicting empty ban declaration')
        return []
    if len(lines) == 1:
        raise ValueError('Empty membership needs an explicit NIL declaration')
    symbols = []
    for line in lines[1:]:
        if line.upper() in {'NIL', 'NONE', 'NO SECURITIES IN BAN', 'NIL,'}:
            if len(lines) != 2:
                raise ValueError('Conflicting empty ban declaration')
            return []
        parts = next(csv.reader([line]))
        if len(parts) != 2 or parts[0].strip() != str(len(symbols) + 1) or not re.fullmatch(r'[A-Z0-9&._-]{1,30}', parts[1].strip()):
            raise ValueError('Malformed ban membership row')
        symbols.append(parts[1].strip())
    if len(symbols) != len(set(symbols)):
        raise ValueError('Duplicate ban symbol')
    return symbols


def parse_mwpl(raw, expected):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError('Empty or oversized MWPL ZIP')
    with zipfile.ZipFile(io.BytesIO(raw)) as zipped:
        entries = [entry for entry in zipped.infolist() if entry.filename.lower().endswith('.csv')]
        if len(entries) != 1 or entries[0].file_size > MAX_BYTES:
            raise ValueError('Expected one bounded combined-OI CSV')
        reader = csv.DictReader(io.StringIO(zipped.read(entries[0]).decode('utf-8-sig')))
        required = {'Date', 'ISIN', 'NSE Symbol', 'MWPL', 'Future Equivalent Open Interest', 'Limit for Next Day'}
        headers = [key.strip() for key in reader.fieldnames or []]
        if len(headers) != len(set(headers)) or not required <= set(headers):
            raise ValueError('Combined-OI schema needs review')
        records = {}
        for original in reader:
            if None in original or any(value is None for value in original.values()):
                raise ValueError('Truncated MWPL row')
            row = {key.strip(): value.strip() for key, value in original.items()}
            symbol = row['NSE Symbol']
            if _date(row['Date']) != expected or not re.fullmatch(r'[A-Z0-9&._-]{1,30}', symbol) or symbol in records:
                raise ValueError('MWPL date/identity mismatch')
            if not re.fullmatch(r'IN[A-Z0-9]{10}', row['ISIN']):
                raise ValueError('Invalid ISIN')
            try:
                limit, oi = Decimal(row['MWPL']), Decimal(row['Future Equivalent Open Interest'])
            except InvalidOperation as exc:
                raise ValueError('Invalid MWPL numeric data') from exc
            if not limit.is_finite() or not oi.is_finite() or limit <= 0 or oi < 0:
                raise ValueError('Invalid MWPL/portfolio FutEq OI')
            records[symbol] = {'symbol': symbol, 'isin': row['ISIN'], 'mwpl': float(limit), 'futeq_oi': float(oi),
                               'utilization_pct': float(oi / limit * 100), 'no_fresh_positions': row['Limit for Next Day'].lower() == 'no fresh positions'}
        if not 100 <= len(records) <= 2000:
            raise ValueError('Incomplete combined-OI universe')
        return records


def _download(client, url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in {'www.nseindia.in', 'www.nseindia.com', 'archives.nseindia.com', 'nsearchives.nseindia.com'} or parsed.username or parsed.password:
        raise ValueError('Unapproved official source URL')
    with client.stream('GET', url) as response:
        response.raise_for_status()
        raw = bytearray()
        for chunk in response.iter_bytes():
            raw.extend(chunk)
            if len(raw) > MAX_BYTES:
                raise ValueError('Report exceeds download limit')
    return bytes(raw)


def _write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(raw)
        temporary = Path(handle.name)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _save_source(root, name, raw, url):
    checksum = hashlib.sha256(raw).hexdigest()
    filename = f'{name}-{checksum[:16]}.raw'
    _write(root / 'originals' / filename, raw)
    return {'url': url, 'sha256': checksum, 'archive_file': filename}


def _read_dated_report(client, meta, directory, name):
    archive_url = f'{ARCHIVE}/{directory}/{name}'
    if meta:
        url = meta.get('filePath', '') + name
        if url != archive_url:
            try:
                return _download(client, url), url
            except (httpx.HTTPError, ValueError):
                pass
    return _download(client, archive_url), archive_url


def collect(now=None, root=None):
    """One bounded run. Daily ban publication is authoritative, not a threshold guess."""
    now = now or datetime.now(timezone.utc)
    root = root or archive_root()
    target, reference, prior = session_dates(now)
    with httpx.Client(timeout=15, follow_redirects=False, headers={'User-Agent': 'Mozilla/5.0', 'Accept': '*/*'}) as client:
        sources = {}
        reports = []
        try:
            catalog_raw = _download(client, CATALOG)
            catalog = json.loads(catalog_raw)
            reports = [row for key in ('CurrentDay', 'PreviousDay', 'FutureDay')
                       for row in catalog.get(key, []) if isinstance(row, dict)]
            sources['catalog'] = _save_source(root, f'catalog-{target}', catalog_raw, CATALOG)
        except (httpx.HTTPError, ValueError, AttributeError, TypeError):
            # The dated official files remain independently verifiable when
            # the reports catalogue is temporarily unavailable.
            pass
        ban_name = f'fo_secban_{target:%d%m%Y}.csv'
        ban_meta = next((row for row in reports if row.get('fileKey') == 'FO-SEC-BAN' and row.get('fileActlName') == ban_name), None)
        ban_raw, ban_url = _read_dated_report(client, ban_meta, 'fo/sec_ban', ban_name)
        banned = parse_ban(ban_raw, target)
        sources['ban'] = _save_source(root, ban_name, ban_raw, ban_url)
        snapshot = {'effective_date': target.isoformat(), 'retrieved_at': now.isoformat(), 'banned': banned,
                    'reference_date': None, 'prior_date': None, 'records': {}, 'sources': sources, 'warnings': []}
        mwpl_name = f'combineoi_{reference:%d%m%Y}.zip'
        meta = next((row for row in reports if row.get('fileKey') == 'FO-COMBINE-OI-EXCHANGE' and row.get('fileActlName') == mwpl_name), None)
        try:
            if meta and _date(meta['tradingDate']) != reference:
                raise ValueError('Previous-session MWPL catalogue date mismatch')
            raw, url = _read_dated_report(client, meta, 'nsccl/mwpl', mwpl_name)
            records = parse_mwpl(raw, reference)
            if {symbol for symbol, row in records.items() if row['no_fresh_positions']} != set(banned):
                raise ValueError('Official ban and next-day restriction reports disagree')
            sources['mwpl'] = _save_source(root, mwpl_name, raw, url)
            snapshot.update(records=records, reference_date=reference.isoformat())
            try:
                prior_name = f'combineoi_{prior:%d%m%Y}.zip'
                prior_raw, prior_url = _read_dated_report(client, meta, 'nsccl/mwpl', prior_name)
                previous = parse_mwpl(prior_raw, prior)
                sources['prior_mwpl'] = _save_source(root, f'combineoi-{prior}', prior_raw, prior_url)
                snapshot['prior_date'] = prior.isoformat()
                for symbol, record in records.items():
                    old = previous.get(symbol)
                    if old and old['isin'] == record['isin']:
                        record['previous_utilization_pct'] = old['utilization_pct']
                        record['change_pp'] = record['utilization_pct'] - old['utilization_pct']
            except (ValueError, httpx.HTTPError, zipfile.BadZipFile, UnicodeError) as exc:
                snapshot['warnings'].append(f'Previous comparable utilization unavailable: {type(exc).__name__}')
        except (ValueError, httpx.HTTPError, zipfile.BadZipFile, UnicodeError, KeyError) as exc:
            snapshot['warnings'].append(f'MWPL unavailable: {type(exc).__name__}: {exc}')
        # Original evidence is immutable by hash; a revised publication gets
        # another dated snapshot and remains recoverable.
        encoded = json.dumps(snapshot, allow_nan=False).encode()
        digest = hashlib.sha256(encoded).hexdigest()[:16]
        _write(root / 'history' / f'{target}-{digest}.json', encoded)
        _write(root / f'{target}.json', encoded)
        return snapshot


def project(snapshot, now, error=None):
    try:
        target, reference, _ = session_dates(now)
    except (ValueError, StopIteration):
        return {'status': 'UNKNOWN', 'reason': 'Verified calendar coverage unavailable', 'rows': []}
    current = bool(snapshot and snapshot.get('effective_date') == target.isoformat())
    mwpl_current = bool(current and snapshot.get('reference_date') == reference.isoformat())
    rows = []
    if current:
        records = snapshot.get('records', {})
        for symbol in sorted(set(records) | set(snapshot['banned'])):
            record = records.get(symbol, {}) if mwpl_current else {}
            in_ban = symbol in snapshot['banned']
            utilization = record.get('utilization_pct')
            watch = 'IN_BAN' if in_ban else 'NONE'
            if utilization is not None:
                if in_ban and utilization <= 85:
                    watch = 'NEAR_EXIT'
                elif not in_ban and utilization >= 90:
                    watch = 'NEAR_ENTRY'
            rows.append({**record, 'symbol': symbol, 'ban_status': 'IN_BAN' if in_ban else 'NOT_IN_BAN', 'watch': watch,
                         'distance_to_threshold_pp': round(utilization - 80 if in_ban else 95 - utilization, 4) if utilization is not None else None})
    return {'status': 'STALE' if snapshot and not current else 'UNKNOWN' if not current else 'PARTIAL' if error or not mwpl_current or snapshot.get('warnings') else 'READY',
            'effective_date': target.isoformat(), 'ban_available': current, 'mwpl_available': mwpl_current,
            'reference_date': snapshot.get('reference_date') if snapshot else None,
            'prior_date': snapshot.get('prior_date') if snapshot else None,
            'retrieved_at': snapshot.get('retrieved_at') if snapshot else None,
            'last_valid_effective_date': snapshot.get('effective_date') if snapshot else None,
            'reason': error or ('Official ban file unavailable for the selected trade date' if not current else None),
            'warnings': snapshot.get('warnings', []) if current else [], 'sources': snapshot.get('sources', {}) if snapshot else {},
            'rows': rows, 'bands': {'near_entry_min_pct': 90, 'near_exit_max_pct': 85},
            'scope': 'Official dated ban membership; previous-session portfolio FutEq OI / MWPL. Watch bands indicate proximity, not predicted entry or exit. Not a trade-permission service.'}


def _refresh():
    global _busy, _error, _checked_at
    try:
        collect()
        failure = None
    except Exception as exc:
        failure = f'Official restriction refresh failed: {type(exc).__name__}: {exc}'
    with _lock:
        _error, _busy, _checked_at = failure, False, datetime.now(timezone.utc).isoformat()


def restrictions_snapshot(now=None, refresh=True):
    global _busy, _attempted
    now = now or datetime.now(timezone.utc)
    root = archive_root()
    snapshot = None
    try:
        target, _, _ = session_dates(now)
        path = root / f'{target}.json'
        if not path.is_file():
            paths = sorted(root.glob('????-??-??.json'))
            path = paths[-1] if paths else path
        snapshot = json.loads(path.read_text())
        for source in snapshot['sources'].values():
            filename = source['archive_file']
            if Path(filename).name != filename or hashlib.sha256((root / 'originals' / filename).read_bytes()).hexdigest() != source['sha256']:
                raise ValueError('Archived source checksum mismatch')
    except (OSError, ValueError, StopIteration, KeyError, TypeError):
        snapshot = None
    with _lock:
        if refresh and os.getenv('JOVADO_FNO_RESTRICTIONS_REFRESH', '1') == '1' and not _busy and time.monotonic() - _attempted >= INTERVAL:
            _busy, _attempted = True, time.monotonic()
            threading.Thread(target=_refresh, daemon=True, name='fno-restrictions').start()
        busy, failure, checked = _busy, _error, _checked_at
    return {**project(snapshot, now, failure), 'refreshing': busy, 'checked_at': checked,
            'refresh_interval_seconds': INTERVAL, 'next_check_seconds': max(0, round(INTERVAL - (time.monotonic() - _attempted)))}


def symbol_restriction(snapshot, symbol):
    row = next((row for row in snapshot['rows'] if row['symbol'] == symbol), None)
    return {**(row or {'symbol': symbol, 'ban_status': 'UNKNOWN', 'watch': 'UNKNOWN'}),
            'effective_date': snapshot.get('effective_date'), 'reference_date': snapshot.get('reference_date'),
            'feed_status': snapshot['status']}


def run_restriction_checks(stop):
    """Catch up at app startup, then bounded checks while the app is running."""
    while not stop.is_set():
        restrictions_snapshot()
        stop.wait(60)
