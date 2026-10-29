"""Collection goals, distinct from provider success and filing deadlines."""
from datetime import date
from app.engines.research.financial_comparisons import quarter_ends, value


def download_requirements(fin, today=None):
    today = today or date.today()
    month = ((today.month - 1) // 3) * 3
    year = today.year
    if month == 0:
        year, month = year - 1, 12
    from calendar import monthrange
    anchor = date(year, month, monthrange(year, month)[1]).isoformat()
    periods = quarter_ends(anchor)
    statement = (fin or {}).get('statements', {}).get('quarterly_income', {})
    missing = {}
    for label in ('Total Revenue', 'Net Income', 'Diluted EPS'):
        missing[label] = [p for p in periods if value(statement, label, p) is None]
    review = [p for p in periods if value(statement, 'Diluted EPS', p) is not None and not (
        statement.get('period_metadata', {}).get(p, {}).get('eps_comparable') is True
        and statement.get('period_metadata', {}).get(p, {}).get('review_note'))]
    annual = (fin or {}).get('statements', {}).get('annual_income', {})
    latest_annual = max((p for p in annual.get('periods', []) if p <= today.isoformat() and value(annual, 'Total Revenue', p) is not None), default=None)
    annual_targets = []
    if latest_annual:
        end = date.fromisoformat(latest_annual)
        annual_targets = [date(end.year - offset, end.month, min(end.day, monthrange(end.year - offset, end.month)[1])).isoformat() for offset in range(6)]
    annual_missing = {label: [p for p in annual_targets if value(annual, label, p) is None] for label in ('Total Revenue', 'Net Income')}
    return {'target_quarters': periods, 'missing_values': missing, 'eps_review_periods': review,
            'annual_cagr_target_periods': annual_targets, 'annual_missing_values': annual_missing,
            'basis_verification_required': (fin or {}).get('basis') not in {'CONSOLIDATED', 'STANDALONE'},
            'next_source': 'Reviewed issuer quarterly results and corporate-action disclosures',
            'note': 'Target quarter ends are collection goals, not filing deadlines. Eight complete comparable quarters are needed for TTM YoY. Provider refreshes cannot guarantee older history.'}
