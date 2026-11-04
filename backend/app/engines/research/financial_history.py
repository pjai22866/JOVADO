"""Durable financial evidence. Sources/bases/currencies are never blended."""
from __future__ import annotations
import hashlib
import json
import os
import re
import uuid
import sqlite3
import fcntl
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from sqlalchemy import text
from app.core.config import BACKEND_ENV_FILE
from app.db.base import engine

CORE_SECTIONS = tuple(f'{frequency}_{kind}' for frequency in ('annual', 'quarterly') for kind in ('income', 'balance', 'cash'))
SECTIONS = (*CORE_SECTIONS, 'cumulative_income', 'cumulative_cash')
REQUIRED = {'annual_income': ('Total Revenue', 'Net Income'), 'annual_balance': ('Total Assets', 'Stockholders Equity'), 'annual_cash': ('Operating Cash Flow',), 'quarterly_income': ('Total Revenue', 'Net Income')}


def safe_symbol(symbol):
    symbol = symbol.upper()
    if not re.fullmatch(r'[A-Z0-9&_.^-]{1,40}', symbol) or symbol in {'.', '..'}:
        raise ValueError('Invalid NSE symbol')
    return symbol


def archive_root():
    return Path(os.environ.get('JOVADO_FINANCIAL_DATA_DIR', str(BACKEND_ENV_FILE.parent.parent / 'data' / 'financials'))).resolve()


def coverage(statements, today=None):
    today = today or date.today()
    streams = {}
    for section in SECTIONS:
        statement = statements.get(section, {})
        periods = statement.get('periods', [])
        rows = {row['label']: row['values'] for row in statement.get('rows', [])}
        observed = [p for i, p in enumerate(periods) if any(i < len(v) and v[i] is not None for v in rows.values())]
        target = 20 if section == 'quarterly_income' else 5 if section.startswith('annual') else None
        expected = []
        if target and section.startswith('quarterly'):
            quarter = (today.month - 1) // 3
            year = today.year
            if quarter == 0:
                quarter, year = 4, year - 1
            for _ in range(target):
                month = quarter * 3
                day = 31 if month in (3, 12) else 30
                expected.append(date(year, month, day).isoformat())
                quarter -= 1
                if quarter == 0:
                    quarter, year = 4, year - 1
        elif target and observed:
            latest = date.fromisoformat(max(observed))
            year = today.year
            while date(year, latest.month, min(latest.day, 28) if latest.month == 2 else latest.day) > today:
                year -= 1
            expected = [date(year-i, latest.month, min(latest.day, 28) if latest.month == 2 else latest.day).isoformat() for i in range(target)]
        missing = [p for p in expected if p not in observed]
        incomplete = []
        for p in expected:
            if p not in periods:
                continue
            index = periods.index(p)
            absent = [label for label in REQUIRED.get(section, ()) if index >= len(rows.get(label, [])) or rows[label][index] is None]
            if absent:
                incomplete.append({'period': p, 'metrics': absent})
        complete = bool(target and expected and not missing and not incomplete)
        streams[section] = {'observed_periods': len(observed), 'target_periods': target, 'latest_period': max(observed, default=None), 'missing_periods': missing, 'incomplete_metrics': incomplete, 'status': 'COMPLETE' if complete else 'PARTIAL' if observed else 'UNAVAILABLE'}
    required = [streams[k] for k in REQUIRED]
    return {'status': 'COMPLETE' if all(s['status'] == 'COMPLETE' for s in required) else 'PARTIAL' if any(s['observed_periods'] for s in streams.values()) else 'UNAVAILABLE', 'as_of': today.isoformat(), 'streams': streams, 'note': 'Targets are five completed annual periods and twenty quarter-end income periods. Recent filings may not yet be due. Quarterly balance/cash cadence is reported as supplied. Coverage is not an audit of the filings.'}


def _json(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(',', ':'))


def save_capture(payload, *, basis='UNDECLARED', return_history=True):
    symbol = safe_symbol(payload['symbol'])
    if basis not in {'UNDECLARED', 'CONSOLIDATED', 'STANDALONE'}:
        raise ValueError('Explicit reporting basis required')
    now = datetime.fromisoformat(payload['retrieved_at'])
    if now.tzinfo is None:
        raise ValueError('Retrieval timestamp must include timezone')
    source = payload['source']
    currency = payload.get('currency') or 'UNDECLARED'
    body = _json(payload)
    digest = hashlib.sha256(body.encode()).hexdigest()
    capture_id = uuid.uuid4().hex
    relative = Path(symbol) / 'captures' / f'{capture_id}.json'
    target = archive_root() / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp')
    temporary.write_text(body, encoding='utf-8')
    temporary.replace(target)
    with engine.begin() as conn:
        conn.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'), {'key': f'financial:{symbol}'})
        conn.execute(text('INSERT INTO india.financial_source_captures (id,symbol,source,retrieved_at,sha256,artifact_path,payload) VALUES (:id,:symbol,:source,:at,:sha,:path,CAST(:payload AS jsonb))'), {'id': capture_id, 'symbol': symbol, 'source': source, 'at': now, 'sha': digest, 'path': str(relative), 'payload': body})
        for section, statement in payload.get('statements', {}).items():
            if section not in SECTIONS:
                raise ValueError('Unknown financial statement section')
            for index, period in enumerate(statement.get('periods', [])):
                if date.fromisoformat(period) > now.date():
                    raise ValueError('Future reporting period')
                values = {row['label']: row['values'][index] for row in statement.get('rows', []) if index < len(row['values']) and row['values'][index] is not None}
                if not values:
                    continue
                params = {'symbol': symbol, 'source': source, 'basis': basis, 'currency': currency, 'section': section, 'period': date.fromisoformat(period)}
                old = conn.execute(text("""SELECT v.metrics FROM india.financial_statement_versions v JOIN india.financial_source_captures p ON p.id=v.capture_id WHERE v.symbol=:symbol AND v.source=:source AND v.basis=:basis AND v.currency=:currency AND v.section=:section AND v.period_end=:period ORDER BY COALESCE(p.payload->>'reported_on','') DESC,v.last_seen DESC LIMIT 1"""), params).scalar()
                # Provider refreshes retain missing fields. Official filings are
                # complete evidence snapshots: carrying a value from a different
                # filing would attach the wrong fact/period provenance to it.
                metrics = values if source.startswith(('NSE official structured · ','BSE official structured · ')) else {**(old or {}), **values}
                serial = _json(metrics)
                params.update(id=uuid.uuid4().hex, at=now, sha=hashlib.sha256(serial.encode()).hexdigest(), capture=capture_id, metrics=serial)
                conn.execute(text('''INSERT INTO india.financial_statement_versions (id,symbol,source,basis,currency,section,period_end,first_seen,last_seen,content_sha256,capture_id,metrics)
                    VALUES (:id,:symbol,:source,:basis,:currency,:section,:period,:at,:at,:sha,:capture,CAST(:metrics AS jsonb))
                    ON CONFLICT ON CONSTRAINT uq_financial_revision DO UPDATE SET last_seen=GREATEST(financial_statement_versions.last_seen,EXCLUDED.last_seen),
                    capture_id=CASE WHEN COALESCE((SELECT payload->>'reported_on' FROM india.financial_source_captures WHERE id=EXCLUDED.capture_id),'') >=
                    COALESCE((SELECT payload->>'reported_on' FROM india.financial_source_captures WHERE id=financial_statement_versions.capture_id),'')
                    THEN EXCLUDED.capture_id ELSE financial_statement_versions.capture_id END'''), params)
    return load_history(symbol, source=source, basis=basis, currency=currency) if return_history else None


def load_history(symbol, *, source='Yahoo Finance', basis='UNDECLARED', currency=None):
    symbol = safe_symbol(symbol)
    from app.engines.research.official_financial_xbrl import READABLE_VERSIONS
    with engine.connect() as conn:
        if currency is None:
            currency = conn.execute(text('SELECT currency FROM india.financial_statement_versions WHERE symbol=:s AND source=:src AND basis=:b ORDER BY last_seen DESC LIMIT 1'), {'s': symbol, 'src': source, 'b': basis}).scalar()
        records = conn.execute(text('''SELECT DISTINCT ON (v.section,v.period_end) v.section,v.period_end,v.metrics,v.last_seen,
            p.payload->>'source_url' AS source_url,p.payload->>'report_sha256' AS report_sha256,
            p.payload->>'accounting_standard' AS accounting_standard,p.payload->>'reported_on' AS reported_on,
            p.payload->'statements'->v.section->'rows' AS source_rows,
            p.payload->'statements'->v.section->'period_metadata'->(v.period_end::text) AS period_metadata
            FROM india.financial_statement_versions v JOIN india.financial_source_captures p ON p.id=v.capture_id
            WHERE v.symbol=:s AND v.source=:src AND v.basis=:b AND v.currency=:c
            AND (v.source !~ '^(NSE|BSE) official structured · ' OR p.payload->>'normalization_version' IN (:version_previous,:version_current))
            AND (v.source !~ '^(NSE|BSE) official structured · ' OR v.section<>'annual_balance'
                 OR (p.payload->'statements'->'annual_income'->'periods') ? (v.period_end::text)
                 OR (p.payload->'statements'->'annual_cash'->'periods') ? (v.period_end::text))
            ORDER BY v.section,v.period_end,COALESCE(p.payload->>'reported_on','') DESC,p.payload->>'normalization_version' DESC,v.last_seen DESC'''), {'s': symbol, 'src': source, 'b': basis, 'c': currency,'version_previous':READABLE_VERSIONS[0],'version_current':READABLE_VERSIONS[-1]}).mappings().all()
    if not records:
        return None
    statements = {}
    for section in SECTIONS:
        items = sorted((r for r in records if r['section'] == section), key=lambda r: r['period_end'], reverse=True)
        labels = sorted({label for r in items for label in r['metrics']})
        units = {}
        for record in items:
            for row in record['source_rows'] or []:
                if row.get('unit') and row['label'] not in units:
                    units[row['label']] = row['unit']
        period_metadata = {}
        for r in items:
            meta = dict(r.get('period_metadata') or {})
            # This source is captured only through Yahoo's quarterly endpoint.
            # It does not establish consolidation basis or EPS adjustment policy.
            if source == 'Yahoo Finance' and section.startswith('quarterly'):
                meta.setdefault('period_kind', 'DISCRETE_QUARTER')
            meta.update(reported_on=r['reported_on'], source_url=r['source_url'])
            period_metadata[r['period_end'].isoformat()] = meta
        statements[section] = {'status': 'READY' if items else 'UNAVAILABLE', 'currency': currency, 'periods': [r['period_end'].isoformat() for r in items], 'rows': [{'label': label, 'values': [r['metrics'].get(label) for r in items], **({'unit':units[label]} if label in units else {})} for label in labels], 'period_metadata': period_metadata, 'reason': None if items else 'No stored statement values.'}
    available = sum(statements[section]['status'] == 'READY' for section in CORE_SECTIONS)
    return {'symbol': symbol, 'source': source, 'basis': 'Consolidation basis not supplied by provider; not inferred.' if basis == 'UNDECLARED' else basis, 'currency': currency, 'retrieved_at': max(r['last_seen'] for r in records).isoformat(), 'status': 'READY' if available == 6 else 'PARTIAL', 'reason': None, 'statements': statements, 'history_coverage': coverage(statements), 'storage': 'Saved financial history; source-reported base currency units; source captures retained.',
        'source_id': source_key(source,basis,currency),
        'accounting_standard': next(iter({r['accounting_standard'] for r in records})) if len({r['accounting_standard'] for r in records}) == 1 else None,
        'provenance': [{'section': r['section'], 'period': r['period_end'].isoformat(), 'source_url': r['source_url'], 'report_sha256': r['report_sha256'], 'accounting_standard': r['accounting_standard'], 'reported_on': r['reported_on']} for r in records if r['source_url']]}



def _download_progress(counts, *, active, latest_attempt, due, now=None):
    now = now or datetime.now(UTC)
    age = (now - latest_attempt).total_seconds() if latest_attempt else None
    state = ('ACTIVE' if age is not None and age <= 900 else 'REVIEW') if active else 'WAITING' if due else 'IDLE'
    return {'status': state, 'worker_active': active, 'last_attempt': latest_attempt,
            'due': due, 'total': sum(counts.values()), 'queued': counts.get('QUEUED', 0),
            'note': 'Worker lock observed; collection is progressing.' if state == 'ACTIVE' else
                    'Worker lock observed, but recent progress is not confirmed.' if state == 'REVIEW' else
                    'Work is due but no financial worker lock was observed.' if state == 'WAITING' else
                    'No collection is due now. Partial history can still require older filings.'}


def _official_download_status():
    path = archive_root() / 'official-downloads.json'
    try:
        payload = json.loads(path.read_text())
        rows = list(payload['documents'].values())
        return {'status': 'AVAILABLE', 'updated_at': payload.get('updated_at'),
                'states': dict(Counter(row['state'] for row in rows)),
                'symbols': sorted({row['symbol'] for row in rows}),
                'note': 'Registered issuer pilot only. Downloaded documents are not reviewed or imported statement values.'}
    except (OSError, ValueError, KeyError, TypeError):
        return {'status': 'UNAVAILABLE', 'states': {}, 'symbols': [],
                'note': 'Official document download ledger is unavailable; no completeness claim.'}


def structured_collection_status():
    """Read saved official progress; no source fetches, queue resets or imports."""
    root=archive_root();stores={}
    for key,filename,lock_name in [('NSE','official-structured.sqlite3','official-structured.lock'),('BSE','official-bse.sqlite3','official-bse.lock'),('normalization','official-normalization.sqlite3','official-normalization.lock')]:
        path=root/filename
        if not path.is_file():
            stores[key]={'status':'UNAVAILABLE','states':{},'worker_active':False};continue
        try:
            with sqlite3.connect(f'file:{path}?mode=ro',uri=True,timeout=2) as db:
                if key=='normalization':
                    from app.engines.research.official_financial_xbrl import VERSION
                    states=dict(db.execute('SELECT state,count(*) FROM documents WHERE version=? GROUP BY state',(VERSION,)))
                    symbols=db.execute("SELECT count(DISTINCT symbol) FROM documents WHERE state='IMPORTED' AND version=?",(VERSION,)).fetchone()[0]
                else:
                    states=dict(db.execute('SELECT state,count(*) FROM documents GROUP BY state'))
                    symbols=db.execute("SELECT count(DISTINCT symbol) FROM documents WHERE state='DOWNLOADED'").fetchone()[0]
            active=False
            if (root/lock_name).is_file():
                with (root/lock_name).open('r') as lock:
                    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:active=True
            stores[key]={'status':'AVAILABLE','states':states,'symbols':symbols,'worker_active':active}
        except (OSError,sqlite3.Error):
            stores[key]={'status':'REVIEW','states':{},'worker_active':False}
    audit=None
    try:
        raw=json.loads((root/'official-collection-final-audit.json').read_text())
        audit={key:raw.get(key) for key in ['checked_at','checked_original_files','checks_passed','selected_downloads_still_queued']}
    except (OSError,ValueError,TypeError):pass
    return {'stores':stores,'last_integrity_audit':audit,
            'note':'Original document counts are not complete reporting periods. Normalized statements retain source/basis/units; EPS and share comparability remain separate checks.'}


def history_status():
    with engine.connect().execution_options(isolation_level='REPEATABLE READ') as conn:
        counts = dict(conn.execute(text('SELECT state,count(*) FROM india.financial_download_queue GROUP BY state')).all())
        samples = [dict(r) for r in conn.execute(text('SELECT symbol,state,last_attempt,last_success,next_attempt,reason,coverage FROM india.financial_download_queue ORDER BY last_attempt DESC NULLS LAST,symbol LIMIT 20')).mappings()]
        captures = conn.execute(text('SELECT count(*) FROM india.financial_source_captures')).scalar()
        versions = conn.execute(text('SELECT count(*) FROM india.financial_statement_versions')).scalar()
        documents = conn.execute(text('SELECT count(*) FROM india.financial_report_documents')).scalar()
        stocks = conn.execute(text('SELECT count(DISTINCT symbol) FROM india.financial_statement_versions')).scalar()
        due = conn.execute(text("SELECT count(*) FROM india.financial_download_queue WHERE state<>'RUNNING' AND next_attempt<=now()")).scalar()
        latest_attempt = conn.execute(text('SELECT max(last_attempt) FROM india.financial_download_queue')).scalar()
        active = conn.execute(text("""SELECT EXISTS(SELECT 1 FROM pg_locks WHERE locktype='advisory'
            AND granted AND classid=0 AND objid=168732091 AND objsubid=1
            AND database=(SELECT oid FROM pg_database WHERE datname=current_database()))""")).scalar()
    return {'states': counts, 'captures': captures, 'statement_versions': versions, 'report_documents': documents,
            'stocks_with_statements': stocks, 'samples': samples,
            'checked_at': datetime.now(UTC).isoformat(),
            'collection': _download_progress(counts, active=bool(active), latest_attempt=latest_attempt, due=due),
            'official_downloads': _official_download_status(),
            'structured_official': structured_collection_status(),
            'official_coverage': official_coverage_status(),
            'note': 'A successful download can still have partial five-year coverage. Yahoo history is limited; older official filings need separate import.'}


def official_coverage_status():
    try:
        data=json.loads((archive_root()/'official-coverage-audit.json').read_text())
        return {'status':'AVAILABLE',**{key:data[key] for key in ('checked_at','mapping_version','universe','states','review_records','review_states','scope')}}
    except (OSError,ValueError,KeyError,TypeError):
        return {'status':'UNAVAILABLE','scope':'Official statement coverage audit has not been saved.'}


def source_key(source, basis, currency):
    return hashlib.sha256(_json([source,basis,currency]).encode()).hexdigest()


def list_history_sources(symbol):
    symbol = safe_symbol(symbol)
    from app.engines.research.official_financial_xbrl import READABLE_VERSIONS
    with engine.connect() as conn:
        rows = conn.execute(text('''SELECT v.source,v.basis,v.currency,count(DISTINCT v.period_end) AS periods,
            min(v.period_end) AS earliest_period,max(v.period_end) AS latest_period,max(v.last_seen) AS last_seen
            FROM india.financial_statement_versions v JOIN india.financial_source_captures p ON p.id=v.capture_id WHERE v.symbol=:symbol
            AND (v.source !~ '^(NSE|BSE) official structured · ' OR p.payload->>'normalization_version' IN (:version_previous,:version_current))
            GROUP BY v.source,v.basis,v.currency ORDER BY v.source,v.basis,v.currency'''), {'symbol':symbol,'version_previous':READABLE_VERSIONS[0],'version_current':READABLE_VERSIONS[-1]}).mappings().all()
    return [{'id':source_key(r['source'],r['basis'],r['currency']), **dict(r)} for r in rows]


def load_preferred_history(symbol):
    """One deterministic source selection for Financials and its health inputs.

    Prefer supported official mapped reports, with consolidated partitions
    first. Never fill their missing periods from a different provider/basis.
    Explicit source selection remains available in the UI and API.
    """
    sources = list_history_sources(symbol)
    official = [item for item in sources if item['source'].startswith(('NSE official structured · ','BSE official structured · '))]
    official.sort(key=lambda item: (item['basis']=='CONSOLIDATED',item['currency']=='INR',str(item['latest_period']),item['periods'],item['source']),reverse=True)
    if official:
        item=official[0]
        return load_history(symbol,source=item['source'],basis=item['basis'],currency=item['currency'])
    return load_history(symbol)


def load_selected_history(symbol, selection):
    for item in list_history_sources(symbol):
        if item['id'] == selection:
            return load_history(symbol, source=item['source'],basis=item['basis'],currency=item['currency'])
    return None
