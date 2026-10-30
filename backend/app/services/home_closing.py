"""Dated closing review, separate from the current-session quote contract."""
from collections import defaultdict
from datetime import timedelta
from math import isfinite


def expected_closing_session(now):
    from app.services.market_data_freshness import INDIA_TIME
    from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
    local = now.astimezone(INDIA_TIME)
    candidate = local.date()
    for _ in range(14):
        try:
            session = build_nse_capital_market_calendar(candidate.year).session_for(candidate)
        except ValueError:
            return None
        if session and session.closes_at <= local:
            return candidate
        candidate -= timedelta(days=1)
    return None


def numeric(value):
    try:
        value = float(value)
        return value if isfinite(value) else None
    except (ValueError, TypeError):
        return None


def closing_projection(day, previous, prices, indices, membership, *, fresh=False):
    day, previous = str(day), str(previous) if previous else None
    index_map = {r['name']: r for r in indices}
    benchmark = index_map.get('Nifty 50')
    def comparable(row):
        return (row and str(row.get('as_of')) == day
                and str(row.get('previous_session')) == previous
                and numeric(row.get('change_pct')) is not None)
    benchmark = benchmark if comparable(benchmark) else None
    by_index = defaultdict(set)
    for r in membership:
        by_index[r['index_name']].add(r['symbol'])
    stocks = []
    for raw in prices:
        close, change = numeric(raw.get('close')), numeric(raw.get('change_pct'))
        if close is None or close <= 0 or change is None:
            continue
        volume = numeric(raw.get('volume'))
        stocks.append({**dict(raw), 'price': close, 'close': close, 'change_pct': change,
            'chg_pct': change, 'as_of': day, 'status': 'EOD',
            'day_open': numeric(raw.get('open')), 'day_high': numeric(raw.get('high')),
            'day_low': numeric(raw.get('low')), 'previous_close': numeric(raw.get('previous_close')),
            'turnover_proxy': close*volume if volume is not None and volume >= 0 else None,
            'vs_nifty_pp': round(change-float(benchmark['change_pct']), 3) if benchmark else None,
            'vwap': None, 'above_vwap': None})
    stock_map = {r['symbol']: r for r in stocks}
    sectors = []
    for row in indices:
        if row.get('category') != 'Sector' or not benchmark or not comparable(row):
            continue
        members = sorted((stock_map[s] for s in by_index[row['name']] if s in stock_map),
                         key=lambda r: r['change_pct'], reverse=True)
        relative = round(float(row['change_pct'])-float(benchmark['change_pct']), 3)
        sectors.append({'index_name': row['name'], 'as_of': day, 'change_pct': row['change_pct'],
            'relative_move_pct': relative, 'leaders': members[:3], 'draggers': list(reversed(members[-3:])),
            'member_total': len(by_index[row['name']]), 'member_covered': len(members)})
    sectors.sort(key=lambda r: r['relative_move_pct'], reverse=True)
    for r in stocks:
        mapped = [s for s in sectors if r['symbol'] in by_index[s['index_name']]]
        if len(mapped) == 1:
            r.update(sector_index=mapped[0]['index_name'], vs_sector_pp=round(r['change_pct']-float(mapped[0]['change_pct']), 3))
    return {'mode': 'CLOSING', 'status': 'READY' if stocks else 'UNAVAILABLE',
        'usable': bool(stocks), 'is_market_open': False, 'cache_status': 'READY',
        'session_date': day, 'as_of': day, 'previous_session': previous, 'fresh': bool(fresh),
        'advances': sum(r['change_pct'] > 0 for r in stocks),
        'declines': sum(r['change_pct'] < 0 for r in stocks),
        'unchanged': sum(r['change_pct'] == 0 for r in stocks),
        'covered': len(stocks), 'universe': len(prices), 'stocks': stocks,
        'members': {name: sorted(symbols) for name, symbols in by_index.items()},
        'indices': indices, 'heatmap': sorted(stocks, key=lambda r: -(r['turnover_proxy'] or 0))[:36],
        'sectors': {'all': sectors, 'leaders': [r for r in sectors if r['relative_move_pct'] > 0],
                    'laggards': sorted((r for r in sectors if r['relative_move_pct'] < 0), key=lambda r:r['relative_move_pct'])},
        'scope': 'Completed-session closes versus the previous stored session; missing prices excluded. Sector/Nifty comparisons require both dates to match. Current stored membership; member ranks are price moves, not weighted contributions.'}


def closing_options(day, rows):
    """Home is a projection of the same EOD option report as Research."""
    from app.domains.option_metrics import eod_option_snapshot
    result = []
    for symbol, name in [('NIFTY', 'Nifty 50'), ('BANKNIFTY', 'Nifty Bank')]:
        report = eod_option_snapshot(day, [r for r in rows if r['symbol'] == symbol], symbol=symbol)
        if report:
            result.append({**report, 'name': name})
    return result
