from datetime import date

from app.services import telegram_research_workflow as workflow
from app.services import telegram_alerts as alerts
from app.services.telegram_gcd_queries import _request_from_update


def test_messages_split_with_source_date_on_every_part():
    messages = workflow.split_messages('Planner', ['x' * 1200] * 8, date(2026, 10, 21))
    assert len(messages) > 1
    assert all(len(m) < 4096 and 'Data as of: 21-10-26' in m for m in messages)
    assert ''.join(messages).count('x' * 1200) == 8


def test_weekend_uses_anchor_dates_not_friday_relative_day_counter(monkeypatch):
    base = {
        'symbol': 'TEST', 'sector': 'Energy', 'industry': 'Oil',
        'cycle': {'anchor_date': '2026-10-26', 'direction': 'bullish', 'sample_years': 8, 'win_rate_pct': 80, 'days_to_window': 10},
        'validation': {'status': 'VALIDATED'},
        'technical': {'daily': {'cycle_alignment': 'ALIGNED'}, 'weekly': {'cycle_alignment': 'ALIGNED'}},
    }
    monkeypatch.setattr(alerts, '_candidate_rows', lambda db, as_of: [base, base, {**base, 'symbol': 'TOOFAR', 'cycle': {**base['cycle'], 'anchor_date': '2026-12-01'}}])
    messages = workflow.weekly_gcd_messages(None, date(2026, 10, 23), date(2026, 10, 24))
    combined = '\n'.join(messages)
    assert combined.count('• TEST') == 1
    assert 'Next 7D' in combined
    assert 'TOOFAR' not in combined
    assert 'PREPARE & TRACK' in combined


def test_new_commands_handle_bot_suffix_and_symbols():
    for mode in ('market', 'flow', 'research'):
        update = {'message': {'chat': {'id': -10, 'type': 'supergroup'}, 'from': {'id': 15}, 'text': f'/{mode}@jovado_bot reliance'}}
        parsed = _request_from_update(update)
        assert parsed['kind'] == mode
        assert parsed['symbol'] == 'RELIANCE'


def test_monthly_keeps_every_candidate_and_unknown_liquidity_out_of_priority(monkeypatch):
    from app.engines.data.jobs import compute_gcd_cycle_radar as radar
    from app.engines.research import seasonality
    import pandas as pd
    candidates = [
        {'symbol': symbol, 'years': 8, 'win_rate': 80, 'avg_return': 8, 'median_return': 6,
         'fno': {'eligible': True, 'data_as_of': '2026-10-21'},
         'price': {'close': 100}, 'delivery': {'liquidity': {'avg_turnover_20d': 20_000_000 if symbol == 'READY' else 0}}}
        for symbol in ('READY', 'PENDING')
    ]
    monkeypatch.setattr(workflow, 'get_monthly_seasonality_universe', lambda *args, **kwargs: {'matches': candidates, 'history_through': '2026-09-30'})
    monkeypatch.setattr(seasonality, '_load_seasonal_window', lambda symbols, month: {})
    monkeypatch.setattr(radar, '_histories', lambda symbols: ({symbol: pd.DataFrame() for symbol in symbols}, {}, {}))
    monkeypatch.setattr(workflow, 'stock_snapshot', lambda symbol, history: {
        'as_of': '2026-10-21', 'structure': {'daily': 'bullish', 'weekly': 'bullish'},
        'technical': {t: {'trend': 'UP', 'cycle_alignment': 'ALIGNED'} for t in ('daily', 'weekly')},
        'delivery': {'data_as_of': '2026-10-21', 'baseline_trend': 'RISING', 'obv': {'trend': 'RISING'}},
    })
    messages = workflow.monthly_messages(date(2026,11,1), date(2026,10,21))
    combined = '\n'.join(messages)
    assert combined.count('• READY ·') == 1
    assert combined.count('• PENDING ·') == 1
    assert 'MOST PRIORITY · 1 stocks' in combined
    assert 'BULLISH F&O · 1 stocks' in combined
    assert 'BULLISH F&O INDEX · 2 stocks' in combined
    assert all(len(message) < 4096 for message in messages)


def test_watchlist_change_is_private_and_failed_delivery_keeps_previous_state(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    prior = {'as_of_date': date(2026,10,19), 'payload': {'daily': 'ALIGNED', 'weekly': 'ALIGNED'}}
    class Database:
        def __init__(self):
            self.writes = []
            self.frozen = None
        def execute(self, query, parameters=None):
            import json
            sql = str(query)
            if "SELECT payload FROM india.telegram_monitor_state" in sql:
                return SimpleNamespace(scalar=lambda: self.frozen)
            if "INSERT INTO india.telegram_monitor_state" in sql:
                self.frozen = json.loads(parameters["payload"])
                return None
            if 'SELECT symbol FROM' in sql:
                return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: ['TEST']))
            if 'SELECT as_of_date,payload FROM india.telegram_watchlist_state' in sql:
                return SimpleNamespace(mappings=lambda: SimpleNamespace(first=lambda: prior))
            self.writes.append(parameters)
        def commit(self): pass
    db = Database()
    monkeypatch.setattr(alerts, 'get_or_create_market_pulse_policy', lambda db: SimpleNamespace(enabled=True, personal_enabled=True))
    monkeypatch.setattr(workflow, 'stock_snapshot', lambda symbol: {
        'as_of': '2026-10-21', 'technical': {'daily': {'cycle_alignment': 'CONFLICTING'}, 'weekly': {'cycle_alignment': 'ALIGNED'}},
        'delivery': {'data_as_of': '2026-10-21', 'baseline_trend': 'FALLING', 'obv': {'trend': 'FALLING'}},
    })
    deliver = Mock(return_value={'sent': 0, 'failed': 1, 'skipped': 0})
    monkeypatch.setattr(alerts, '_deliver_event', deliver)
    workflow.watchlist_changes(db, 'test', date(2026,10,21))
    assert deliver.call_args.args[2].group_enabled is False
    assert deliver.call_args.kwargs["photo"].startswith(b"\x89PNG")
    fields = db.frozen["report"]["changes"][0]["fields"]
    assert {"field":"daily","before":"ALIGNED","after":"CONFLICTING"} in fields
    frozen = db.frozen
    monkeypatch.setattr(workflow, "stock_snapshot", lambda _: (_ for _ in ()).throw(AssertionError("retry must reuse frozen report")))
    assert not db.writes
    deliver.return_value = {'sent': 1, 'failed': 0, 'skipped': 0}
    workflow.watchlist_changes(db, 'test', date(2026,10,21))
    assert len(db.writes) == 1
    assert db.frozen == frozen
