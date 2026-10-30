from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.domains.option_metrics import eod_option_snapshot, option_oi_metrics, minimum_payout
from app.services.home_closing import closing_options
from app.services.home_options import summarise_chain

DAY = date(2026, 10, 27)
NOW = datetime(2026, 10, 27, 6, tzinfo=timezone.utc)


def chain():
    return [{"strike": 100, "call": {"oi": 100}, "put": {"oi": 10}},
            {"strike": 110, "call": {"oi": 10}, "put": {"oi": 100}}]


def test_max_pain_tie_is_lowest_strike_and_units_do_not_change_minimum():
    calls = [(Decimal(100), Decimal(100)), (Decimal(110), Decimal(10))]
    puts = [(Decimal(100), Decimal(10)), (Decimal(110), Decimal(100))]
    assert minimum_payout(calls, puts) == (Decimal(100), Decimal(1000))
    assert minimum_payout([(k, v * 25) for k, v in calls], [(k, v * 25) for k, v in puts])[0] == 100


def test_live_and_eod_share_calculation_and_input_order_does_not_change_identity():
    eod = []
    live = []
    for row in chain():
        live.append({"expiry": str(DAY), "underlying_key": "NSE_INDEX|Nifty 50",
                     "underlying_spot_price": 105, "strike_price": row["strike"],
                     **{side + "_options": {"market_data": leg} for side, leg in row.items() if side != "strike"}})
        for side, option_type in (("call", "CE"), ("put", "PE")):
            eod.append({"symbol": "NIFTY", "expiry": DAY, "strike": row["strike"],
                        "option_type": option_type, "oi": row[side]["oi"], "close": 3})
    research = eod_option_snapshot(DAY, eod, symbol="NIFTY")
    home = closing_options(DAY, eod)[0]
    current = summarise_chain("Nifty 50", live, str(DAY), NOW)
    for key in ("pcr", "max_pain", "call_oi", "put_oi", "calculation_version"):
        assert research[key] == home[key] == current[key]
    assert research["snapshot_id"] == home["snapshot_id"]
    assert eod_option_snapshot(DAY, list(reversed(eod)), symbol="NIFTY")["snapshot_id"] == home["snapshot_id"]
    assert current["snapshot_id"] != home["snapshot_id"]  # Distinct observation times/sources.


def test_missing_leg_suppresses_metrics_but_zero_is_a_valid_observation():
    rows = chain()
    rows[0]["put"] = {}
    report = option_oi_metrics(rows, identity="A", as_of=DAY, expiry=DAY)
    assert report["pcr"] is None and report["max_pain"] is None
    rows[0]["put"] = {"oi": 0}
    assert option_oi_metrics(rows, identity="A", as_of=DAY, expiry=DAY)["max_pain"] is not None
    empty = [{"strike": 100, "call": {"oi": 0}, "put": {"oi": 0}}]
    result = option_oi_metrics(empty, identity="A", as_of=DAY, expiry=DAY)
    assert result["pcr"] is None and result["max_pain"] is None


@pytest.mark.parametrize("bad", [-1, float("nan"), float("inf"), None])
def test_invalid_oi_never_produces_max_pain(bad):
    rows = chain()
    rows[0]["call"]["oi"] = bad
    try:
        result = option_oi_metrics(rows, identity="A", as_of=DAY, expiry=DAY)
    except ValueError:
        return
    assert result["max_pain"] is None and result["pcr"] is None


def test_duplicate_strikes_are_rejected_and_changed_expiry_changes_identity():
    with pytest.raises(ValueError):
        option_oi_metrics(chain() + chain()[:1], identity="A", as_of=DAY, expiry=DAY)
    first = option_oi_metrics(chain(), identity="A", as_of=DAY, expiry=DAY)
    second = option_oi_metrics(chain(), identity="A", as_of=DAY, expiry=date(2026, 11, 3))
    assert first["snapshot_id"] != second["snapshot_id"]


def test_legacy_buildup_uses_canonical_materiality():
    from app.engines.research.fo_data import _classify_buildup
    assert _classify_buildup(.01, .01)[0] == "NO_MATERIAL_CHANGE"
    assert _classify_buildup(.01, 5)[0] == "MIXED"
    assert _classify_buildup(-1, 5)[0] == "SHORT_BUILDUP"


def test_futures_materiality_is_applied_before_rounding_and_missing_is_not_zero():
    from app.domains.fno_metrics import futures_changes, previous_exchange_session
    assert futures_changes(100.2499, 100, 102, 100)["group"] == "MIXED"
    assert futures_changes(100.25, 100, 102, 100)["group"] == "LONG_BUILDUP"
    assert futures_changes(100, None, 102, 100)["price_change_pct"] is None
    assert futures_changes(100, 100, 0, 100)["oi_change_pct"] == -100
    assert previous_exchange_session(date(2026, 10, 26)) == date(2026, 10, 23)


def test_research_loader_and_home_share_the_same_eod_identity(monkeypatch):
    from app.engines.research import fo_data
    rows = [{"symbol": "NIFTY", "expiry": DAY, "strike": row["strike"], "option_type": option_type,
             "oi": row[side]["oi"], "close": 3}
            for row in chain() for side, option_type in (("call", "CE"), ("put", "PE"))]
    class Result:
        def __init__(self, value): self.value = value
        def scalar(self): return self.value
        def mappings(self): return self
        def all(self): return self.value
    class Connection:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def execute(self, query, params):
            query = str(query)
            if "MAX(date)" in query: return Result(DAY)
            if "india.prices" in query: return Result(105)
            return Result(rows)
    class Engine:
        def connect(self): return Connection()
    monkeypatch.setattr(fo_data, "engine", Engine())
    report = fo_data.get_options_snapshot("NIFTY")
    home = closing_options(DAY, rows)[0]
    for key in ("snapshot_id", "expiry", "as_of", "pcr", "max_pain", "call_oi", "put_oi"):
        assert report[key] == home[key]
    assert report["spot"] == 105
    assert report["pcr_signal"] is None
