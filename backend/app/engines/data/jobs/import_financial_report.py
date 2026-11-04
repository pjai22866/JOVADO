"""Archive an official report and optionally import its independently prepared values.
No PDF extraction or consolidation basis is guessed. Import values retain their source.
"""
import argparse
import hashlib
import json
import shutil
import math
from copy import deepcopy
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlparse
from sqlalchemy import text
from app.db.base import engine
from app.engines.research.financial_history import archive_root, safe_symbol, save_capture, SECTIONS


def archive_document(symbol, path, source_url, note):
    symbol = safe_symbol(symbol)
    parsed = urlparse(source_url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('An HTTPS official source URL is required')
    path = Path(path)
    if path.stat().st_size > 64 * 1024 * 1024 or not path.read_bytes().startswith(b'%PDF-'):
        raise ValueError('Expected a PDF under 64 MB')
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    relative = Path(symbol) / 'reports' / f'{digest}.pdf'
    target = archive_root() / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copyfile(path, target)
    with engine.begin() as conn:
        conn.execute(text('''INSERT INTO india.financial_report_documents (sha256,symbol,source_url,artifact_path,retrieved_at,note)
            VALUES (:sha,:symbol,:url,:path,now(),:note) ON CONFLICT DO NOTHING'''), {'sha': digest, 'symbol': symbol, 'url': source_url, 'path': str(relative), 'note': note})
    return digest


def normalize_reviewed_values(payload, symbol):
    """Require explicit units so crore/lakh figures cannot masquerade as rupees."""
    payload = deepcopy(payload)
    if payload.get('symbol') != safe_symbol(symbol) or payload.get('currency') != 'INR':
        raise ValueError('Expected matching NSE symbol and INR reporting currency')
    reported_on = date.fromisoformat(payload.get('reported_on', ''))
    if reported_on > date.today():
        raise ValueError('Report date cannot be in the future')
    if not payload.get('statements') or any(k not in SECTIONS for k in payload['statements']):
        raise ValueError('Valid financial statement sections required')
    scales = {'INR': 1, 'INR_CRORE': 10000000, 'INR_LAKH': 100000, 'INR_PER_SHARE': 1, 'COUNT': 1, 'PERCENT': 1, 'RATIO': 1}
    for statement in payload['statements'].values():
        periods = statement['periods']
        if len(set(periods)) != len(periods) or any(date.fromisoformat(p) > reported_on for p in periods):
            raise ValueError('Duplicate or future periods')
        if len({r['label'] for r in statement['rows']}) != len(statement['rows']):
            raise ValueError('Duplicate metric labels')
        for period, meta in statement.get('period_metadata', {}).items():
            if period not in periods or not isinstance(meta, dict):
                raise ValueError('Review metadata must refer to a supplied period')
            if meta.get('period_kind') not in {None, 'DISCRETE_QUARTER', 'ANNUAL', 'CUMULATIVE_YTD', 'INSTANT'}:
                raise ValueError('Unsupported financial period kind')
            if 'eps_comparable' in meta and not isinstance(meta['eps_comparable'], bool):
                raise ValueError('EPS comparability must be an explicit boolean')
            if (meta.get('eps_comparable') or meta.get('shares_verified_through')) and len(meta.get('review_note', '').strip()) < 20:
                raise ValueError('EPS/share verification requires an evidence review note')
            if meta.get('shares_verified_through') and not (date.fromisoformat(period) <= date.fromisoformat(meta['shares_verified_through']) <= date.today()):
                raise ValueError('Share verification date must be between period end and today')
        for row in statement['rows']:
            unit = row.get('unit')
            if unit not in scales:
                raise ValueError('Each imported metric requires an explicit supported unit')
            if len(row['values']) != len(periods):
                raise ValueError('Metric values must match period count')
            if any(v is not None and (isinstance(v, bool) or not isinstance(v, (int,float)) or not math.isfinite(v)) for v in row['values']):
                raise ValueError('Finite numeric values or null required')
            row['original_unit'], row['original_values'] = unit, list(row['values'])
            row['values'] = [None if v is None else v * scales[unit] for v in row['values']]
            row['unit'] = 'INR' if unit in {'INR_CRORE','INR_LAKH'} else unit
    payload['normalized_amount_unit'] = 'INR'
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--symbol', required=True)
    parser.add_argument('--pdf', required=True)
    parser.add_argument('--source-url', required=True)
    parser.add_argument('--note', required=True, help='Reporting period and basis shown in document')
    parser.add_argument('--values-json', help='Reviewed normalized values; never automatic OCR')
    parser.add_argument('--basis', choices=['CONSOLIDATED','STANDALONE'])
    parser.add_argument('--accounting-standard', choices=['IND_AS','IFRS','INDIAN_GAAP'], help='Required for numerical imports; standards are kept in separate source groups')
    args = parser.parse_args()
    payload = None
    if args.values_json:
        if not args.basis or not args.accounting_standard:
            parser.error('--basis and --accounting-standard are required when importing statement values')
        payload = json.loads(Path(args.values_json).read_text())
        payload = normalize_reviewed_values(payload,safe_symbol(args.symbol))
        # The issuer/standard group joins compatible years; each report URL remains in its capture.
        payload.update(source=f'{safe_symbol(args.symbol)} imported reports · {args.accounting_standard}', source_url=args.source_url, accounting_standard=args.accounting_standard, retrieved_at=datetime.now(UTC).isoformat())
    digest = archive_document(args.symbol, args.pdf, args.source_url, args.note)
    if payload:
        payload['report_sha256'] = digest
        saved = save_capture(payload, basis=args.basis)
        print(json.dumps({'report_sha256': digest, 'coverage': saved['history_coverage']}, default=str))
    else:
        print(json.dumps({'report_sha256': digest, 'values_imported': False}))


if __name__ == '__main__':
    main()
