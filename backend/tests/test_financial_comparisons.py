from copy import deepcopy
from datetime import date

import pytest

from app.engines.research.financial_comparisons import (
    build_ttm, build_observation, build_comparison, peer_score, quarter_ends,
)

TODAY = date(2026, 10, 29)


def history():
    periods = quarter_ends('2026-09-30')
    return {'symbol': 'TEST', 'source': 'TEST imported reports · IND_AS',
            'basis': 'CONSOLIDATED', 'accounting_standard': 'IND_AS', 'currency': 'INR',
            'statements': {
                'quarterly_income': {'periods': periods, 'rows': [
                    {'label': 'Total Revenue', 'values': [120] * 4 + [100] * 4},
                    {'label': 'Net Income', 'values': [12] * 4 + [10] * 4},
                    {'label': 'Diluted EPS', 'values': [1.2] * 4 + [1] * 4}],
                    'period_metadata': {p: {'period_kind': 'DISCRETE_QUARTER', 'eps_comparable': True,
                        'review_note': 'Reviewed dilution and split-adjusted comparable EPS.',
                        'reported_on': '2026-10-15'} for p in periods}},
                'quarterly_balance': {'periods': ['2026-09-30'], 'rows': [
                    {'label': 'Stockholders Equity', 'values': [1000]},
                    {'label': 'Ordinary Shares Number', 'values': [100]}],
                    'period_metadata': {'2026-09-30': {'shares_verified_through': '2026-10-28',
                        'review_note': 'Reviewed issued ordinary shares and subsequent corporate actions.',
                        'reported_on': '2026-10-15'}}},
            }}


def observation(fin=None, **kwargs):
    return build_observation(fin or history(),
        {'date': '2026-10-28', 'expected_session': '2026-10-28', 'close': 100},
        industry='IT Services', model='NON_FINANCIAL', today=TODAY, **kwargs)


def peers(subject):
    result = []
    for i in range(5):
        peer = deepcopy(subject)
        peer['symbol'] = f'PEER{i}'
        peer['metrics'].update(eps_ttm_yoy=i * 10, revenue_ttm_yoy=i * 10,
                               trailing_pe=(i + 1) * 10, price_to_book=i + 1)
        result.append(peer)
    return result


def test_ttm_uses_eight_consecutive_discrete_quarters_not_adjacent_yoy():
    fin = history()
    result = build_ttm(fin, TODAY)
    assert result['totals']['revenue']['value'] == 480
    assert result['totals']['previous_revenue']['value'] == 400
    assert result['metrics'][1]['value'] == 20
    fin['statements']['quarterly_income']['periods'][3] = '2023-12-31'
    result = build_ttm(fin, TODAY)
    assert result['metrics'][1]['value'] is None
    assert result['metrics'][1]['missing_periods'] == ['2025-12-31']


def test_cumulative_ytd_cannot_enter_ttm_and_eps_requires_explicit_review():
    fin = history()
    meta = fin['statements']['quarterly_income']['period_metadata']
    meta['2026-09-30']['period_kind'] = 'CUMULATIVE_YTD'
    assert build_ttm(fin, TODAY)['totals']['revenue']['value'] is None
    meta['2026-09-30']['period_kind'] = 'DISCRETE_QUARTER'
    del meta['2026-09-30']['eps_comparable']
    result = build_ttm(fin, TODAY)
    assert result['metrics'][1]['value'] == 20
    assert result['metrics'][0]['value'] is None
    assert 'split/bonus' in result['metrics'][0]['reason']


def test_local_pe_and_pb_use_verified_eps_and_ordinary_shares():
    result = observation()
    assert result['metrics']['trailing_pe'] == pytest.approx(100 / 4.8)
    assert result['metrics']['price_to_book'] == 10
    assert result['metrics']['price_to_sales'] == pytest.approx(10000 / 480)
    fin = history()
    fin['statements']['quarterly_balance']['period_metadata']['2026-09-30']['shares_verified_through'] = '2026-10-01'
    assert observation(fin)['metrics']['price_to_book'] is None


def test_percentiles_ties_inversion_and_contributions_are_reproducible():
    subject = observation()
    subject['metrics'].update(eps_ttm_yoy=20, revenue_ttm_yoy=20, trailing_pe=20, price_to_book=2)
    growth = peer_score(subject, peers(subject), 'growth')
    assert growth['score'] == 50
    assert [row['contribution'] for row in growth['breakdown']] == [30, 20]
    valuation = peer_score(subject, peers(subject), 'valuation')
    assert valuation['score'] == 70
    assert valuation['breakdown'][0]['peer_median'] == 30


@pytest.mark.parametrize('field,bad', [('basis', 'STANDALONE'), ('industry', 'Software'),
    ('price_date', '2026-10-27'), ('period', '2026-06-30'), ('currency', 'USD'),
    ('accounting_standard', 'IFRS'), ('source_family', 'Yahoo Finance')])
def test_incompatible_peer_withheld_and_explained(field, bad):
    subject = observation()
    cohort = peers(subject)
    cohort[0][field] = bad
    result = peer_score(subject, cohort, 'growth')
    assert result['score'] is None
    assert result['peer_count'] == 4
    assert len(result['excluded']) == 1


def test_common_cohort_no_reweighting_negative_multiples_or_duplicate_subject():
    subject = observation()
    cohort = peers(subject)
    cohort[0]['metrics']['price_to_book'] = -1
    cohort += [deepcopy(cohort[1]), deepcopy(subject)]
    result = peer_score(subject, cohort, 'valuation')
    assert result['peer_count'] == 4
    assert result['score'] is None
    assert all(row['percentile'] is None for row in result['breakdown'])


def test_unknown_basis_and_stale_history_block_scores_even_with_all_numbers():
    fin = history()
    fin['basis'] = 'Consolidation basis not supplied by provider; not inferred.'
    subject = observation(fin)
    assert peer_score(subject, peers(subject), 'growth')['score'] is None
    old = build_observation(history(), {'date': '2027-05-28', 'close': 100, 'expected_session': '2027-05-28'},
                            industry='IT Services', model='NON_FINANCIAL', today=date(2027, 5, 29))
    assert peer_score(old, peers(old), 'growth')['score'] is None


def test_negative_growth_base_and_future_filing_are_not_scored():
    fin = history()
    fin['statements']['quarterly_income']['rows'][0]['values'][4:] = [-100] * 4
    assert build_ttm(fin, TODAY)['metrics'][1]['value'] is None
    fin['statements']['quarterly_income']['period_metadata']['2026-09-30']['reported_on'] = '2026-10-29'
    assert any('after the price date' in issue for issue in observation(fin)['issues'])


def test_financial_institution_growth_model_is_not_industrial_revenue_growth():
    subject = observation()
    subject['model'] = 'BANK'
    assert 'separate' in peer_score(subject, peers(subject), 'growth')['reason']


def test_tasks_show_exact_missing_quarters_and_annual_context_is_not_ttm_score():
    from app.engines.research.financial_health import build_financial_health
    from app.engines.research.financial_peer_service import attach_comparison
    fin = history()
    fin['statements']['quarterly_income']['periods'].pop()
    subject = observation(fin)
    result = build_comparison(subject, [])
    assert any('2024-12-31' in task['missing_periods'] for task in result['tasks'])
    report = attach_comparison(build_financial_health(fin, sector='Technology', today=TODAY), result)
    card = next(c for c in report['cards'] if c['key'] == 'growth')
    assert card['total_inputs'] == 2 and card['score'] is None
    assert card['metrics'][0]['key'] == 'eps_ttm_yoy'
    assert card['context_metrics'][0]['key'] == 'revenue_yoy'


def test_backfill_plan_targets_recent_quarters_even_if_saved_history_is_stale():
    from app.engines.research.financial_requirements import download_requirements
    fin = history()
    fin['statements']['quarterly_income']['periods'] = ['2025-06-30']
    result = download_requirements(fin, TODAY)
    assert result['target_quarters'][0] == '2026-09-30'
    assert '2026-09-30' in result['missing_values']['Total Revenue']
    assert 'not filing deadlines' in result['note']


def test_review_import_requires_evidence_note_and_rejects_future_share_verification():
    from app.engines.data.jobs.import_financial_report import normalize_reviewed_values
    fin = history()
    fin['reported_on'] = '2026-10-15'
    for statement in fin['statements'].values():
        for row in statement['rows']:
            row['unit'] = 'INR_PER_SHARE' if row['label'] == 'Diluted EPS' else 'COUNT' if row['label'] == 'Ordinary Shares Number' else 'INR'
    meta = fin['statements']['quarterly_income']['period_metadata']['2026-09-30']
    meta['review_note'] = ''
    with pytest.raises(ValueError, match='evidence review note'):
        normalize_reviewed_values(fin, 'TEST')
    meta['review_note'] = 'Reviewed dilution and split-adjusted comparable EPS.'
    fin['statements']['quarterly_balance']['period_metadata']['2026-09-30']['shares_verified_through'] = '2099-12-31'
    with pytest.raises(ValueError, match='Share verification date'):
        normalize_reviewed_values(fin, 'TEST')
