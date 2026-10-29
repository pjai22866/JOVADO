"""Export a saved-data pilot audit and exact issuer-backfill requirements.

Read-only by default. Does not request provider data or mark pending reviews done.
"""
import argparse
import json
from pathlib import Path

from app.engines.research.financial_health import get_financial_health
from app.engines.research.financial_history import load_history
from app.engines.research.financial_requirements import download_requirements



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--symbols', default='TCS,LT,HDFCBANK')
    parser.add_argument('--output', help='Optional local audit JSON file')
    args = parser.parse_args()
    results = []
    for symbol in [s.strip().upper() for s in args.symbols.split(',') if s.strip()]:
        report = get_financial_health(symbol)
        results.append({'symbol': symbol, 'as_of': report['as_of'], 'model': report['model'],
                        'comparison': report['comparison'],
                        'download_requirements': download_requirements(load_history(symbol))})
    output = json.dumps(results, indent=2, allow_nan=False)
    if args.output:
        Path(args.output).write_text(output + '\n')
    print(json.dumps([{'symbol': r['symbol'], 'quarter_coverage': r['comparison']['quarter_coverage'],
                       'growth_score': r['comparison']['growth']['score'],
                       'valuation_score': r['comparison']['valuation']['score'],
                       'candidate_peers': r['comparison']['universe_count'],
                       'missing_revenue_quarters': r['download_requirements']['missing_values']['Total Revenue']}
                      for r in results], indent=2))


if __name__ == '__main__':
    main()
