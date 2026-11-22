from datetime import date, timedelta
import json

import pandas as pd

from app.engines.research import gcd_cycle
from app.engines.research.gcd_cycle import _confirmation_scorecard, _json_safe, _out_of_sample_validation, _participation_context, _research_summary, _research_summary_snapshot, _risk_profile


def _history(delivery_values: list[float]) -> pd.DataFrame:
    start = date(2026, 9, 1)
    from app.domains.technical_screener.delivery import regular_delivery_dates
    dates = list(regular_delivery_dates(date(2026, 11, 20)))[-len(delivery_values):]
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


def test_gcd_does_not_treat_an_old_benchmark_close_as_current_market_regime(monkeypatch):
    benchmark = pd.Series(
        range(60),
        index=pd.date_range("2026-09-01", periods=60, freq="B"),
        dtype=float,
    )
    monkeypatch.setattr(gcd_cycle, "_cached_index_series", lambda _index_name: benchmark)

    regime = gcd_cycle._benchmark_regime(
        "Nifty 50",
        "bullish",
        expected_as_of=date(2026, 12, 1),
    )

    assert regime["status"] == "UNAVAILABLE"
    assert "expected 2026-12-01" in regime["reason"]


def test_cycle_evidence_dates_are_safe_to_store_in_postgres_jsonb():
    evidence = {
        "annual_results": [
            {"entry_date": date(2026, 10, 15), "exit_date": date(2026, 11, 5)},
        ]
    }

    stored = _json_safe(evidence)

    assert stored["annual_results"][0]["entry_date"] == "2026-10-15"
    assert json.loads(json.dumps(stored))["annual_results"][0]["exit_date"] == "2026-11-05"


def _annual(year: int, intended: float, adverse: float, peak: int = 7) -> dict:
    return {
        "year": year,
        "intended_return_pct": intended,
        "maximum_adverse_pct": adverse,
        "sessions_to_peak": peak,
    }


def test_gcd_validation_keeps_newest_two_years_out_of_the_discovery_read():
    annual = [_annual(2020 + index, value, -value / 2) for index, value in enumerate([4, 6, 5, 7, 3, 2])]

    validation = _out_of_sample_validation(annual)

    assert validation["status"] == "VALIDATED"
    assert validation["training_years"] == 4
    assert validation["test_years"] == 2
    assert validation["test_win_rate_pct"] == 100.0


def test_gcd_validation_marks_short_history_unproven_and_risk_describes_range():
    annual = [_annual(2021 + index, value, adverse, peak=5 + index) for index, (value, adverse) in enumerate([(6, -2), (3, -5), (-1, -14), (4, -4), (2, -7)])]

    validation = _out_of_sample_validation(annual)
    risk = _risk_profile(annual)

    assert validation["status"] == "UNPROVEN"
    assert risk["status"] == "VARIABLE"
    assert risk["worst_adverse_pct"] == 14.0
    assert risk["median_sessions_to_peak"] == 7.0


def test_gcd_research_summary_explains_wait_as_timing_not_missing_delivery_data():
    summary = _research_summary(
        plan={"posture": "PREPARE"},
        technical={"daily": {"cycle_alignment": "MIXED"}, "weekly": {"cycle_alignment": "CONFLICTING"}},
        validation={"status": "WEAK"},
        market_regime={"overall": "NEUTRAL", "market": {"status": "UNAVAILABLE"}, "sector": {"status": "UNAVAILABLE"}},
        participation={"delivery": {"trend": "FALLING"}, "pre_cycle_delivery": {"signal": "WAIT"}},
    )

    assert "Held-out validation is weak" in summary
    assert "benchmarks are unavailable" in summary
    assert "Daily is mixed and Weekly is conflicting" in summary
    assert "more than 20 calendar days away" in summary
    assert summary.endswith("prepare a watchlist only.")


def test_gcd_research_summary_marks_partial_benchmark_history_as_building():
    summary = _research_summary(
        plan={"posture": "PREPARE"},
        technical={"daily": {"cycle_alignment": "ALIGNED"}, "weekly": {"cycle_alignment": "ALIGNED"}},
        validation={"status": "VALIDATED"},
        market_regime={
            "overall": "NEUTRAL",
            "market": {"status": "UNAVAILABLE", "index_name": "Nifty 50", "history_observations": 24, "required_observations": 50},
            "sector": {"status": "UNAVAILABLE", "index_name": "Energy", "history_observations": 19, "required_observations": 50},
        },
        participation={"delivery": {"trend": "RISING"}, "pre_cycle_delivery": {"signal": "BUILDING"}},
    )

    assert "benchmark history is building (Nifty 50 24/50, Energy 19/50 completed closes)" in summary


def test_gcd_research_summary_snapshot_keeps_current_checks_explicit():
    summary = _research_summary_snapshot(
        plan={"posture": "PREPARE"},
        technical={"daily": {"cycle_alignment": "MIXED"}, "weekly": {"cycle_alignment": "CONFLICTING"}},
        market_regime={"overall": "NEUTRAL"},
        seasonality={"status": "ALIGNED"},
        confirmation={
            "status": "CAUTION",
            "supporting_checks": 1,
            "checks": [{"key": "participation", "status": "CONFLICTING"}],
        },
        outcome_tracking={"status": "WAITING", "current": None},
    )

    assert summary == {
        "status": "CAUTION",
        "supporting_checks": 1,
        "total_checks": 1,
        "seasonality": "ALIGNED",
        "daily_alignment": "MIXED",
        "weekly_alignment": "CONFLICTING",
        "participation": "CONFLICTING",
        "market_regime": "NEUTRAL",
        "outcome": "WAITING",
        "posture": "PREPARE",
    }


def test_confirmation_scorecard_keeps_historical_score_separate_from_current_checks():
    card = _confirmation_scorecard(
        validation={"status": "VALIDATED"},
        seasonality={"status": "ALIGNED", "summary": "Seasonality agrees."},
        technical={"daily": {"cycle_alignment": "ALIGNED"}, "weekly": {"cycle_alignment": "ALIGNED"}},
        market_regime={"overall": "SUPPORTIVE", "note": "Current market context."},
        participation={
            "delivery": {"trend": "RISING"},
            "pre_cycle_delivery": {"signal": "BUILDING"},
            "obv": {"trend": "RISING"},
            "reaction": {"label": "ACCUMULATION"},
        },
    )

    assert card["status"] == "CONFIRMED"
    assert card["supporting_checks"] == 5
    assert {item["key"] for item in card["checks"]} == {"historical", "seasonality", "technical", "participation", "market_regime"}
    assert "does not alter the historical GCD score" in card["note"]


def test_missing_session_is_not_a_fading_pre_cycle_signal():
    history = _history([40.0] * 21).drop(index=18)
    context = _participation_context(history, {"state": "UPCOMING", "days_to_window": 5})
    assert context["pre_cycle_delivery"]["signal"] == "UNAVAILABLE"
