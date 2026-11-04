"""Auditable TTM arithmetic and a conservative, versioned peer comparison.

No provider EPS is presumed split-adjusted. No annual or cumulative filing is
treated as a discrete quarter. Scores require a common, complete peer cohort.
"""
from calendar import monthrange
from datetime import date
from math import isfinite
from statistics import median

VERSION = 'jovado-peer-research-v2'
MIN_PEERS = 5  # Product coverage floor, not a statistical guarantee.
WEIGHTS = {'growth': {'eps_ttm_yoy': .6, 'revenue_ttm_yoy': .4},
           'valuation': {'trailing_pe': .6, 'price_to_book': .4}}
LABELS = {'eps_ttm_yoy': 'TTM EPS growth', 'revenue_ttm_yoy': 'TTM revenue growth',
          'trailing_pe': 'TTM P/E', 'price_to_book': 'P/B'}


def number(value):
    try:
        value = float(value) if not isinstance(value, bool) else None
        return value if value is not None and isfinite(value) else None
    except (ValueError, TypeError):
        return None


def value(statement, label, period):
    periods = statement.get('periods', [])
    if period not in periods:
        return None
    index = periods.index(period)
    row = next((r for r in statement.get('rows', []) if r['label'] == label), {})
    values = row.get('values', [])
    return number(values[index]) if index < len(values) else None


def quarter_ends(anchor, count=8):
    """Calendar quarter ends only; other fiscal calendars stay explicitly pending."""
    if not anchor:
        return []
    anchor = date.fromisoformat(anchor)
    if anchor.month % 3 or anchor.day != monthrange(anchor.year, anchor.month)[1]:
        return []
    result = []
    for offset in range(count):
        index = anchor.year * 12 + anchor.month - 1 - offset * 3
        year, month = index // 12, index % 12 + 1
        result.append(date(year, month, monthrange(year, month)[1]).isoformat())
    return result


def build_ttm(fin, today):
    statement = (fin or {}).get('statements', {}).get('quarterly_income', {})
    periods = statement.get('periods', [])
    anchor = max((p for p in periods if p <= today.isoformat() and any(
        value(statement, label, p) is not None for label in ('Total Revenue', 'Net Income', 'Diluted EPS'))), default=None)
    expected = quarter_ends(anchor)
    metadata = statement.get('period_metadata', {})

    def collect(label, window, eps=False):
        missing, review, inputs = [], [], []
        for period in window:
            amount = value(statement, label, period)
            meta = metadata.get(period, {})
            if amount is None:
                missing.append(period)
            # Known provider quarterly endpoint; reviewed issuer imports require
            # explicit per-period metadata, including derived Q4 evidence.
            discrete = meta.get('period_kind') == 'DISCRETE_QUARTER'
            if amount is not None and not discrete:
                review.append(f'{period}: confirm discrete quarter (not YTD/annual)')
            if amount is not None and eps and not (meta.get('eps_comparable') is True and meta.get('review_note')):
                review.append(f'{period}: verify diluted EPS and split/bonus comparability')
            reported = meta.get('reported_on')
            if reported and reported > today.isoformat():
                review.append(f'{period}: filing was not available by the calculation date')
            inputs.append({'label': label, 'period': period, 'value': amount,
                           'unit': 'INR_PER_SHARE' if eps else 'CURRENCY',
                           'reported_on': reported, 'source_url': meta.get('source_url'),
                           'review_note': meta.get('review_note')})
        total = sum(i['value'] for i in inputs) if len(window) == 4 and not missing and not review else None
        return {'value': total, 'missing_periods': missing, 'reviews': review, 'inputs': inputs}

    totals = {}
    for key, label in [('revenue', 'Total Revenue'), ('profit', 'Net Income'), ('eps', 'Diluted EPS')]:
        totals[key] = collect(label, expected[:4], key == 'eps')
        totals[f'previous_{key}'] = collect(label, expected[4:], key == 'eps')
    metrics = []
    for key, label in [('eps', 'EPS growth · TTM YoY'), ('revenue', 'Revenue growth · TTM YoY')]:
        current, previous = totals[key], totals[f'previous_{key}']
        a, b = current['value'], previous['value']
        growth = (a / b - 1) * 100 if a is not None and b is not None and b > 0 else None
        reasons = []
        missing = current['missing_periods'] + previous['missing_periods']
        if not expected:
            reasons.append('A supported calendar-quarter income period is required.')
        if missing:
            reasons.append('Missing comparable quarters: ' + ', '.join(missing) + '.')
        reasons += current['reviews'] + previous['reviews']
        if b is not None and b <= 0:
            reasons.append('Prior TTM value is zero or negative; percentage growth is not ranked.')
        if anchor and (today - date.fromisoformat(anchor)).days > 180:
            reasons.append('Latest income quarter is older than 180 days.')
        metrics.append({'key': f'{key}_ttm_yoy', 'label': label, 'unit': 'PERCENT',
                        'value': round(growth, 6) if growth is not None else None,
                        'period': anchor, 'formula': '(Latest four-quarter total / preceding four-quarter total − 1) × 100',
                        'reason': ' '.join(dict.fromkeys(reasons)) or None,
                        'inputs': current['inputs'] + previous['inputs'], 'missing_periods': missing,
                        'current_total': a, 'previous_total': b})
    return {'period': anchor, 'expected_periods': expected,
            'observed_periods': sum(p in periods for p in expected), 'totals': totals, 'metrics': metrics}


def build_observation(fin, quote, *, industry, model, today):
    """Only locally reproducible ratios enter the comparison, never Yahoo multiples."""
    fin, quote = fin or {}, quote or {}
    ttm = build_ttm(fin, today)
    price = number(quote.get('close'))
    price_date = quote.get('date')
    issues = []
    if fin.get('basis') not in {'CONSOLIDATED', 'STANDALONE'}:
        issues.append('Reporting basis needs verification.')
    if not fin.get('accounting_standard'):
        issues.append('Accounting standard needs verification.')
    if not industry:
        issues.append('Industry classification is missing.')
    if not fin.get('currency') or fin['currency'] != 'INR':
        issues.append('INR financial reporting is required for this NSE comparison.')
    if not price_date or price is None or price <= 0 or price_date > today.isoformat() or quote.get('expected_session') != price_date:
        issues.append('A positive close for the last completed NSE session is required.')
    if not ttm['period'] or (today - date.fromisoformat(ttm['period'])).days > 180:
        issues.append('A current income quarter (at most 180 days old) is required.')
    for statement in fin.get('statements', {}).values():
        for meta in statement.get('period_metadata', {}).values():
            if price_date and meta.get('reported_on') and meta['reported_on'] > price_date:
                issues.append('Selected statement includes a filing released after the price date.')
                break
    # No look-ahead backtest is implied by a current quote + latest history view.
    eps = ttm['totals']['eps']['value']
    pe = price / eps if price is not None and price > 0 and eps is not None and eps > 0 else None
    balance = fin.get('statements', {}).get('quarterly_balance', {})
    balance_period = max((p for p in balance.get('periods', []) if p <= (price_date or '') and value(balance, 'Stockholders Equity', p) is not None), default=None)
    equity = value(balance, 'Stockholders Equity', balance_period)
    shares = value(balance, 'Ordinary Shares Number', balance_period)
    meta = balance.get('period_metadata', {}).get(balance_period, {})
    shares_verified = bool(price_date and meta.get('shares_verified_through', '') >= price_date and meta.get('review_note'))
    valid_balance = bool(balance_period and (today - date.fromisoformat(balance_period)).days <= 180)
    pb = price * shares / equity if price is not None and price > 0 and shares is not None and shares > 0 and equity is not None and equity > 0 and shares_verified and valid_balance else None
    revenue = ttm['totals']['revenue']['value']
    ps = price * shares / revenue if price is not None and price > 0 and shares is not None and shares > 0 and revenue is not None and revenue > 0 and shares_verified and valid_balance else None
    metrics = {m['key']: m['value'] for m in ttm['metrics']}
    metrics.update(trailing_pe=pe, price_to_book=pb, price_to_sales=ps)
    ratio_metrics = [
        {'key': 'trailing_pe', 'label': 'P/E · calculated TTM', 'unit': 'RATIO', 'value': pe, 'period': ttm['period'],
         'formula': 'Completed-session close / verified four-quarter diluted EPS',
         'reason': None if pe is not None else 'Four comparable, verified diluted EPS quarters and a positive TTM EPS are required.',
         'inputs': [{'label': 'Completed-session close', 'value': price, 'period': price_date, 'unit': 'QUOTE_INR'}] + ttm['totals']['eps']['inputs']},
        {'key': 'price_to_book', 'label': 'P/B · calculated', 'unit': 'RATIO', 'value': pb, 'period': balance_period,
         'formula': 'Completed-session close × verified ordinary shares / parent equity',
         'reason': None if pb is not None else 'Recent positive parent equity and ordinary shares verified through the price date are required.',
         'inputs': [{'label': 'Completed-session close', 'value': price, 'period': price_date, 'unit': 'QUOTE_INR'},
                    {'label': 'Parent equity', 'value': equity, 'period': balance_period, 'unit': 'CURRENCY'},
                    {'label': 'Ordinary shares', 'value': shares, 'period': balance_period, 'unit': 'COUNT'}]},
    ]
    return {'symbol': fin.get('symbol'), 'industry': industry, 'model': model,
            'source_family': 'Yahoo Finance' if fin.get('source') == 'Yahoo Finance' else 'Official structured filings' if str(fin.get('source','')).startswith(('NSE official structured · ','BSE official structured · ')) else 'Reviewed issuer reports',
            'basis': fin.get('basis'), 'accounting_standard': fin.get('accounting_standard'),
            'currency': fin.get('currency'), 'price_date': price_date, 'period': ttm['period'],
            'balance_period': balance_period, 'metrics': metrics, 'issues': list(dict.fromkeys(issues)),
            'ttm': ttm, 'valuation_metrics': ratio_metrics}


def peer_score(subject, peers, dimension):
    weights = WEIGHTS[dimension]
    # Match the *entire* cohort for all scored metrics, not a different set per row.
    fields = ['industry', 'model', 'source_family', 'basis', 'accounting_standard', 'currency', 'price_date', 'period']
    if dimension == 'valuation':
        fields.append('balance_period')
    reasons = list(subject['issues'])
    if dimension == 'growth' and subject['model'] != 'NON_FINANCIAL':
        reasons.append('Financial institutions require a separate operating-growth model.')
    for key in weights:
        n = number(subject['metrics'].get(key))
        if n is None or (dimension == 'valuation' and n <= 0):
            reasons.append(f'{LABELS[key]}: a valid comparable input is missing.')
    eligible, excluded, seen = [], [], {subject['symbol']}
    for peer in sorted(peers, key=lambda p: p['symbol'] or ''):
        if peer['symbol'] in seen:
            continue
        seen.add(peer['symbol'])
        why = list(peer['issues'])
        why += [f'Different {field.replace("_", " ")}' for field in fields if peer.get(field) != subject.get(field)]
        why += [f'Missing/invalid {LABELS[key]}' for key in weights if number(peer['metrics'].get(key)) is None or (dimension == 'valuation' and peer['metrics'][key] <= 0)]
        if why:
            excluded.append({'symbol': peer['symbol'], 'reasons': why})
        else:
            eligible.append(peer)
    if len(eligible) < MIN_PEERS:
        reasons.append(f'{len(eligible)}/{MIN_PEERS} minimum comparable peers available.')
    breakdown = []
    for key, weight in weights.items():
        values = [p['metrics'][key] for p in eligible]
        own = number(subject['metrics'].get(key))
        rank = None
        if not reasons:
            rank = 100 * (sum(v < own for v in values) + .5 * sum(v == own for v in values)) / len(values)
            if dimension == 'valuation':
                rank = 100 - rank
        breakdown.append({'key': key, 'weight': weight * 100, 'stock_value': own,
                          'peer_median': median(values) if values else None,
                          'percentile': rank, 'contribution': rank * weight if rank is not None else None})
    score = round(sum(row['contribution'] for row in breakdown)) if not reasons else None
    return {'score': score, 'status': 'PROVISIONAL' if score is not None else 'PENDING',
            'reason': ' '.join(reasons) or None, 'peer_count': len(eligible), 'minimum_peers': MIN_PEERS,
            'peers': [{'symbol': p['symbol'], 'values': {key: p['metrics'][key] for key in weights}} for p in eligible],
            'excluded': excluded, 'breakdown': breakdown,
            'formula': '100 × (peers below + 0.5 × tied peers) / peer count; valuation uses 100 − percentile. Subject excluded. Weighted sum; no missing-input reweighting.'}


def build_comparison(subject, peers):
    ttm = subject['ttm']
    tasks = []
    for metric in ttm['metrics']:
        if metric['reason']:
            tasks.append({'key': metric['key'], 'title': metric['label'], 'reason': metric['reason'], 'missing_periods': metric['missing_periods']})
    for i, reason in enumerate(subject['issues']):
        tasks.append({'key': f'comparability_{i}', 'title': 'Verify comparability', 'reason': reason, 'missing_periods': []})
    for metric in subject['valuation_metrics']:
        if metric['reason']:
            tasks.append({'key': metric['key'], 'title': metric['label'], 'reason': metric['reason'], 'missing_periods': []})
    scores = {dimension: peer_score(subject, peers, dimension) for dimension in WEIGHTS}
    for dimension, score in scores.items():
        if score['peer_count'] < MIN_PEERS:
            tasks.append({'key': f'{dimension}_peers', 'title': f'Complete {dimension} peers', 'reason': f'Collect and verify at least {MIN_PEERS} other companies with the same industry, reporting basis, accounting standard, financial period and price date.', 'missing_periods': []})
    return {'version': VERSION, 'price_date': subject['price_date'], 'financial_period': subject['period'],
            'basis': subject['basis'], 'industry': subject['industry'], 'quarter_coverage': {'observed': ttm['observed_periods'], 'required': 8, 'periods': ttm['expected_periods']},
            'growth': scores['growth'], 'valuation': scores['valuation'], 'growth_metrics': ttm['metrics'],
            'valuation_metrics': subject['valuation_metrics'], 'tasks': tasks,
            'rules': ['Growth: verified TTM EPS YoY 60%, TTM revenue YoY 40%. Annual growth is separate context.',
                      'Valuation: locally calculated positive TTM P/E 60%, P/B 40%. Provider P/S and EV/EBITDA are context only.',
                      'Minimum five other complete peers; exact industry, model, basis, accounting standard, source family, currency, financial and price dates. Valuation also matches balance period.',
                      'Zero/negative growth bases and nonpositive earnings/equity are not ranked. No missing input becomes zero.',
                      'Peer scores are provisional research ranks. Thresholds/weights have not been historically calibrated.',
                      'This is a current completed-session comparison, not an intraday or point-in-time historical valuation model.']}
