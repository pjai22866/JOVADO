"""Read saved financial partitions and completed-session prices; never download."""
from sqlalchemy import text

from app.db.base import engine
from app.engines.research.financial_comparisons import build_observation, build_comparison
from app.engines.research.financial_history import load_history, list_history_sources
from app.engines.research.financial_requirements import download_requirements


def comparison_for_history(fin, *, symbol, industry, model, price_date, today):
    fin = fin or {'symbol': symbol}
    with engine.connect() as conn:
        rows = conn.execute(text('''WITH facts AS (
            SELECT DISTINCT ON (symbol) symbol,payload->'company_facts' AS info
            FROM india.financial_source_captures
            WHERE source='Yahoo Finance' AND payload->'company_facts' IS NOT NULL
            ORDER BY symbol,retrieved_at DESC
        ), universe AS (
            SELECT COALESCE(s.symbol,f.symbol) AS symbol,COALESCE(NULLIF(s.industry,''), f.info->>'industry') AS industry
            FROM india.sectors s FULL OUTER JOIN facts f ON s.symbol=f.symbol
        )
        SELECT u.symbol,u.industry,p.close,p.date,
            EXISTS (SELECT 1 FROM india.financial_statement_versions v WHERE v.symbol=u.symbol) AS has_history
        FROM universe u LEFT JOIN india.prices p ON p.symbol=u.symbol AND p.date=:at
        WHERE u.industry=:industry OR u.symbol=:symbol ORDER BY u.symbol'''),
            {'at': price_date, 'industry': industry, 'symbol': symbol}).mappings().all()
        own_close = conn.execute(text('SELECT close FROM india.prices WHERE symbol=:symbol AND date=:at'),
                                 {'symbol': symbol, 'at': price_date}).scalar()
    quote = {'date': str(price_date) if price_date else None, 'close': own_close,
             'expected_session': str(price_date) if price_date else None}
    subject = build_observation(fin, quote, industry=industry, model=model, today=today)
    peers = []
    for row in rows:
        if row['symbol'] == symbol or not industry:
            continue
        if not row['has_history']:
            history = None
        elif (fin or {}).get('source') == 'Yahoo Finance':
            history = load_history(row['symbol'])
        else:
            history = None
            for source in list_history_sources(row['symbol']):
                if source['basis'] != (fin or {}).get('basis') or source['currency'] != (fin or {}).get('currency'):
                    continue
                candidate = load_history(row['symbol'], source=source['source'], basis=source['basis'], currency=source['currency'])
                if candidate and candidate.get('accounting_standard') == (fin or {}).get('accounting_standard'):
                    history = candidate
                    break
        # Keep missing histories in excluded evidence instead of silently narrowing
        # the apparent industry universe to those with convenient data.
        history = history or {'symbol': row['symbol']}
        peers.append(build_observation(history,
            {'date': str(row['date']) if row['date'] else None, 'close': row['close'],
             'expected_session': str(price_date) if price_date else None},
            industry=row['industry'], model=model, today=today))
    result = build_comparison(subject, peers)
    result['universe_count'] = len(peers)
    result['source'] = (fin or {}).get('source')
    result['download_requirements'] = download_requirements(fin, today)
    return result


def attach_comparison(report, comparison):
    """Annual checklist growth stays inspectable, never presented as a TTM rank."""
    report['version'] = comparison['version']
    report['comparison'] = comparison
    for key in ('growth', 'valuation'):
        card = next(c for c in report['cards'] if c['key'] == key)
        old_metrics = card['metrics']
        card.update(score=comparison[key]['score'], status=comparison[key]['status'],
                    reason=comparison[key]['reason'], metrics=comparison[f'{key}_metrics'],
                    context_metrics=old_metrics, score_note='TradON v2 provisional peer rank; not historically calibrated.')
        card['total_inputs'] = len(card['metrics'])
        card['available_inputs'] = sum(m['value'] is not None for m in card['metrics'])
    report['methodology']['label'] = 'TradON peer research v2 · provisional'
    report['methodology']['rules'] = [rule for rule in report['methodology']['rules']
        if not rule.startswith(('Growth:', 'Valuation scores'))] + comparison['rules']
    return report
