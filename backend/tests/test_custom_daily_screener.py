from datetime import date

import pytest

from app.api import technical_screener as api
from app.domains.technical_screener.custom_daily import CustomDaily, combine_checks


@pytest.mark.parametrize(("mode", "inputs", "expected"), [
    ("AND", ["MATCH", "DATA_REQUIRED"], "DATA_REQUIRED"),
    ("AND", ["NO_MATCH", "DATA_REQUIRED"], "NO_MATCH"),
    ("OR", ["NO_MATCH", "DATA_REQUIRED"], "DATA_REQUIRED"),
    ("OR", ["MATCH", "DATA_REQUIRED"], "MATCH"),
])
def test_missing_evidence_remains_unknown_when_needed(mode, inputs, expected):
    assert combine_checks(mode, inputs) == expected


def test_catalog_contains_daily_sections_and_no_intraday_rules():
    families = {family["id"]: {condition["id"] for condition in family["conditions"]}
                for family in api.custom_daily_catalog()["families"]}
    assert set(families) == {"sma", "delivery", "ohlc", "price-action", "candlestick", "trend",
                              "volume", "oscillators", "relative-strength"}
    assert api.ORB_CARD["id"] not in families["price-action"]
    assert api.VOLUME_SHOCKER["id"] not in families["volume"]
    assert {"stock_leaders", "nifty_outperformance", "sector_outperformance"} == families["relative-strength"]


def test_combined_scan_uses_one_session_and_reuses_distinct_batches(monkeypatch):
    day = date(2026, 11, 13)
    monkeypatch.setattr(api, "latest_completed_market_date", lambda now: (day, None))
    monkeypatch.setattr(api, "_daily_window", lambda db, now, needed: [day])
    monkeypatch.setattr(api, "screen_universe", lambda *args: ["A", "B"])
    calls = []

    def batch(db, rule, index_name, now):
        calls.append(rule.family)
        if rule.family == "sma":
            return {"as_of_date": day, "rows": [{"symbol": "A", "status": "MATCH", "lhs": 51, "rhs": 50},
                                               {"symbol": "B", "status": "NO_MATCH"}]}
        return {"as_of_date": day, "expected_date": day, "rows": [
            {"symbol": "A", "status": "NO_MATCH", "rs_vs_nifty": 2, "sector_rs": {"Energy": 1}},
            {"symbol": "B", "status": "NO_MATCH", "rs_vs_nifty": 2, "sector_rs": {}},
        ]}

    monkeypatch.setattr(api, "_custom_daily_rule_batch", batch)
    sma = {"family": "sma", "condition": "above"}
    settings = CustomDaily.model_validate({"groups": [
        {"rules": [sma] * 6},
        {"mode": "OR", "rules": [
            {"family": "relative-strength", "condition": "nifty_outperformance", "threshold": 1},
            {"family": "relative-strength", "condition": "sector_outperformance", "threshold": 0},
        ]},
    ]})
    result = api.custom_daily_results(settings, db=None)
    assert calls == ["sma", "relative-strength"]
    assert result["coverage"] == {"total": 2, "evaluated": 2, "needs_data": 0, "matches": 1}
    assert result["rows"][0]["checks"][-1] == [
        "MATCH", None, {"rs_vs_nifty": 2, "rs_vs_sector": 1, "sector": "Energy"},
    ]
    assert result["rows"][1]["checks"][-1][0] == "DATA_REQUIRED"
    assert len(result["rows"][0]["checks"]) == 8
