from datetime import date

from app.engines.data.jobs.compute_index_participation_snapshots import summarize_index_participation


def _snapshot(*, delivery: str = "RISING", obv: str = "RISING", volume_ratio: float = 1.3) -> dict:
    return {
        "status": "READY",
        "baseline_trend": delivery,
        "obv": {"status": "READY", "trend": obv},
        "volume": {"vs_own_20d": volume_ratio},
    }


def test_index_summary_counts_only_covered_constituents_and_marks_partial_data():
    result = summarize_index_participation(
        index_name="Nifty Test",
        constituents=["AAA", "BBB", "CCC"],
        symbol_context={
            "AAA": {"has_price": True, "snapshot": _snapshot()},
            "BBB": {"has_price": True, "snapshot": _snapshot(delivery="STABLE", obv="FALLING", volume_ratio=0.9)},
        },
        seasonality={"AAA": {"years": 7, "average_return_pct": 2.1}, "BBB": {"years": 6, "average_return_pct": -1.2}},
        source_through=date(2026, 10, 17),
    )

    assert result["status"] == "PARTIAL"
    assert result["price_coverage_count"] == 2
    assert result["delivery_rising_count"] == 1
    assert result["obv_rising_count"] == 1
    assert result["volume_expansion_count"] == 1
    assert result["seasonality_positive_count"] == 1
    assert "price coverage 2/3" in result["reason"]


def test_index_summary_never_invents_breadth_for_an_index_without_constituents():
    result = summarize_index_participation(
        index_name="Value-only index", constituents=[], symbol_context={}, seasonality={}, source_through=date(2026, 10, 17)
    )

    assert result["status"] == "UNAVAILABLE"
    assert result["constituent_count"] == 0


def test_stale_stock_is_not_current_price_or_flow_coverage():
    result = summarize_index_participation(
        index_name="Test", constituents=["OLD"],
        symbol_context={"OLD": {"has_price": True, "price_date": "2026-10-19", "snapshot": _snapshot()}},
        seasonality={}, source_through=date(2026, 10, 21),
    )
    assert result["price_coverage_count"] == 0
    assert result["delivery_coverage_count"] == 0
    assert result["obv_rising_count"] == 0
