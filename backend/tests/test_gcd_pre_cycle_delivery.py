from datetime import date, timedelta
import json

import pandas as pd

from app.engines.research.gcd_cycle import _json_safe, _participation_context


def _history(delivery_values: list[float]) -> pd.DataFrame:
    start = date(2026, 9, 1)
    dates = [start + timedelta(days=index) for index in range(len(delivery_values))]
    # The calculation only needs date, OHLCV and delivery.  Keep price and
    # volume stable so the assertion isolates pre-cycle delivery behaviour.
    return pd.DataFrame({
        "DATE": pd.to_datetime(dates),
        "open": [100.0] * len(dates),
        "high": [102.0] * len(dates),
        "low": [99.0] * len(dates),
        "close": [101.0] * len(dates),
        "volume": [100_000] * len(dates),
        "deliv_pct": delivery_values,
    })


def test_pre_cycle_delivery_marks_sustained_build_up_against_own_baseline():
    history = _history([40.0] * 10 + [48.0] * 10)
    participation = _participation_context(
        history,
        {"state": "UPCOMING", "days_to_window": 5},
    )

    pre_cycle = participation["pre_cycle_delivery"]
    assert pre_cycle["status"] == "PRE_CYCLE_WINDOW"
    assert pre_cycle["signal"] == "BUILDING"
    assert pre_cycle["above_baseline_days_15"] >= 8
    assert pre_cycle["five_vs_20d"] > 1


def test_pre_cycle_delivery_does_not_evaluate_a_far_away_cycle():
    history = _history([45.0] * 20)
    participation = _participation_context(
        history,
        {"state": "UPCOMING", "days_to_window": 45},
    )

    pre_cycle = participation["pre_cycle_delivery"]
    assert pre_cycle["status"] == "NOT_YET_RELEVANT"
    assert pre_cycle["signal"] == "WAIT"


def test_cycle_evidence_dates_are_safe_to_store_in_postgres_jsonb():
    evidence = {
        "annual_results": [
            {"entry_date": date(2026, 10, 15), "exit_date": date(2026, 11, 5)},
        ]
    }

    stored = _json_safe(evidence)

    assert stored["annual_results"][0]["entry_date"] == "2026-10-15"
    assert json.loads(json.dumps(stored))["annual_results"][0]["exit_date"] == "2026-11-05"
