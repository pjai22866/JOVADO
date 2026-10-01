from app.engines.research import sector_stock_action_desk as desk


def _sectors(days: int):
    return {
        "sectors": [
            {"index_name": "Nifty Auto", "outperformance_pct": 2.0},
            {"index_name": "Nifty IT", "outperformance_pct": -1.0},
        ]
    }


def _stock_relative(index_name: str, days: int):
    return {
        "stocks": [
            {
                "symbol": f"{index_name}-LEADER",
                "stock_return_pct": 5.0,
                "vs_nifty_pct": 3.0,
                "vs_sector_pct": 1.0,
                "nifty_outperform_streak_days": 4,
                "sector_outperform_streak_days": 3,
            },
            {
                "symbol": f"{index_name}-LAGGARD",
                "stock_return_pct": -3.0,
                "vs_nifty_pct": -2.0,
                "vs_sector_pct": -1.0,
                "nifty_outperform_streak_days": 0,
                "sector_outperform_streak_days": 0,
            },
        ]
    }


def test_action_desk_keeps_bullish_and_bearish_evidence_separate(monkeypatch):
    desk._CACHE.clear()
    monkeypatch.setattr(desk, "get_sector_relative_strength", _sectors)
    monkeypatch.setattr(desk, "get_index_stock_relative_strength", _stock_relative)
    monkeypatch.setattr(
        desk,
        "get_index_constituents",
        lambda index_name: {"stocks": [{"symbol": f"{index_name}-LEADER", "rsi": 51.0, "obv_trend": "Rising", "deliv_state": "high", "divergence": "BULLISH"}]},
    )
    monkeypatch.setattr(
        desk,
        "get_index_gfs_candidates",
        lambda index_name: {"candidates": [{"symbol": f"{index_name}-LEADER", "status": "WATCHING_BULLISH", "reason": "40-zone base"}]},
    )

    result = desk.get_sector_stock_action_desk(20)

    bullish = next(row for row in result["rows"] if row["side"] == "BULLISH")
    bearish = next(row for row in result["rows"] if row["side"] == "BEARISH")
    assert bullish["sector"] == "Nifty Auto"
    assert bullish["gfs_status"] == "WATCHING_BULLISH"
    assert bullish["next_review"] == "Review GFS pullback context"
    assert bearish["sector"] == "Nifty IT"
    assert bearish["symbol"].endswith("LAGGARD")


def test_action_desk_rejects_an_unapproved_window():
    desk._CACHE.clear()
    assert desk.get_sector_stock_action_desk(60)["error"] == "days must be one of 5, 10, 15 or 20"
