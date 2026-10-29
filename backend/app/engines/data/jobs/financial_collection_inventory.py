"""Export all NSE EQ collection states, including undiscovered official sources."""
import argparse
from collections import Counter
import csv
from datetime import UTC, datetime
import json
from pathlib import Path

from sqlalchemy import text

from app.db.base import engine
from app.engines.data.jobs.download_official_financials import Ledger, REGISTRY, summary


def inventory():
    ledger = Ledger()
    with engine.connect() as conn:
        records = conn.execute(text('''WITH facts AS (
            SELECT DISTINCT ON (symbol) symbol,payload->'company_facts'->>'website' AS website
            FROM india.financial_source_captures
            WHERE source='Yahoo Finance' AND payload->'company_facts' IS NOT NULL
            ORDER BY symbol,retrieved_at DESC
        ), statements AS (
            SELECT symbol,
                count(DISTINCT period_end) FILTER (WHERE section='annual_income') AS annual_columns,
                count(DISTINCT period_end) FILTER (WHERE section='quarterly_income') AS quarter_columns
            FROM india.financial_statement_versions WHERE source='Yahoo Finance'
            GROUP BY symbol
        ), reports AS (
            SELECT symbol,count(*) AS count FROM india.financial_report_documents GROUP BY symbol
        )
        SELECT n.symbol,n.name,f.website,q.state AS provider_state,q.last_attempt,q.last_success,
            q.reason,q.coverage->'research_readiness' AS requirements,
            COALESCE(s.annual_columns,0) AS provider_annual_columns,
            COALESCE(s.quarter_columns,0) AS provider_quarter_columns,
            COALESCE(r.count,0) AS archived_pdf_count
        FROM india.nse_symbols n LEFT JOIN facts f ON f.symbol=n.symbol
            LEFT JOIN india.financial_download_queue q ON q.symbol=n.symbol
            LEFT JOIN statements s ON s.symbol=n.symbol LEFT JOIN reports r ON r.symbol=n.symbol
        WHERE n.series='EQ' ORDER BY n.symbol''')).mappings().all()
    rows = []
    for record in records:
        row = dict(record)
        requirements = row.pop('requirements') or {}
        documents = [d for d in ledger.data['documents'].values() if d['symbol'] == row['symbol']]
        states = dict(Counter(d['state'] for d in documents))
        discovery_states = dict(Counter(d['state'] for d in ledger.data['discovery'].values() if d['symbol'] == row['symbol']))
        row.update(official_source_status='REGISTERED' if row['symbol'] in REGISTRY else 'SOURCE_DISCOVERY_REQUIRED',
                   official_download_states=json.dumps(states, sort_keys=True),
                   official_discovery_states=json.dumps(discovery_states, sort_keys=True),
                   missing_revenue_quarters=';'.join(requirements.get('missing_values', {}).get('Total Revenue', [])),
                   missing_eps_quarters=';'.join(requirements.get('missing_values', {}).get('Diluted EPS', [])),
                   requirements_status='AVAILABLE' if requirements else 'PENDING_REFRESH',
                   numeric_review_status='NOT_CERTIFIED_BY_DOWNLOAD',
                   target_income_quarters=20, target_annual_observations=6)
        rows.append(row)
    return rows, {'as_of': datetime.now(UTC).isoformat(), 'universe': len(rows),
                  'provider_states': dict(Counter(r['provider_state'] or 'NOT_QUEUED' for r in rows)),
                  'stocks_with_provider_income': sum(bool(r['provider_annual_columns'] or r['provider_quarter_columns']) for r in rows),
                  'official': summary(ledger),
                  'note': 'Blank missing-quarter lists mean requirements are not yet computed, not complete coverage. Saved columns and PDFs are not verified inputs. Official adapters currently cover registered issuers only.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, help='CSV inventory destination')
    parser.add_argument('--summary-output', help='Optional JSON summary destination')
    args = parser.parse_args()
    rows, report = inventory()
    with Path(args.output).open('w', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]) if rows else ['symbol'], lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    if args.summary_output:
        Path(args.summary_output).write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
