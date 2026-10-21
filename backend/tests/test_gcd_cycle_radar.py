from app.engines.research.gcd_cycle_radar import _stale


def test_stale_radar_keeps_last_verified_rows_available_for_manual_review():
    candidate = {"symbol": "RELIANCE", "cycle": {"state": "UPCOMING"}}

    result = _stale(
        "Showing the last verified GCD Radar batch while today’s fresh batch is pending.",
        30,
        data_as_of="2026-10-16",
        freshness={"fresh": False, "expected_market_date": "2026-10-19"},
        coverage={"candidate_count": 1},
        candidates=[candidate],
    )

    assert result["status"] == "STALE"
    assert result["data_as_of"] == "2026-10-16"
    assert result["candidates"] == [candidate]
    assert "last verified GCD Radar rows" in result["note"]
