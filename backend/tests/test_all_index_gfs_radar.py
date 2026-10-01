from app.engines.research import all_index_gfs_radar as radar


def _history(close: float) -> list[dict]:
    return [{"date": "2026-09-28", "open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 1000, "deliv_pct": 50}]


def test_radar_de_duplicates_a_stock_and_keeps_every_index_membership(monkeypatch):
    def candidate(symbol, frame):
        if symbol == "TCS":
            return None
        return {
            "symbol": symbol,
            "status": "WATCHING_BULLISH",
            "reason": "Developing 40-zone lifecycle.",
            "monthly": {"as_of": "2026-09-28"},
            "weekly": {"as_of": "2026-09-26"},
            "daily": {"as_of": "2026-09-28"},
        }

    monkeypatch.setattr(radar, "get_positional_candidate", candidate)
    memberships = {
        "INFY": [
            {"index_name": "Nifty IT", "category": "Sector"},
            {"index_name": "Nifty 50", "category": "Broad"},
        ],
        "TCS": [{"index_name": "Nifty IT", "category": "Sector"}],
    }

    result = radar._assemble_radar(memberships, {"INFY": _history(100), "TCS": _history(200)})

    assert result["index_count"] == 2
    assert result["universe_count"] == 2
    assert result["analysed_count"] == 2
    assert len(result["candidates"]) == 1
    assert result["candidates"][0]["symbol"] == "INFY"
    assert {membership["index_name"] for membership in result["candidates"][0]["index_memberships"]} == {"Nifty IT", "Nifty 50"}
