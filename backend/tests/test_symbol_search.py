from app.api.research import symbols as symbol_api


def test_stock_search_uses_upstox_when_local_catalogue_is_empty(monkeypatch):
    monkeypatch.setattr(symbol_api, "search_symbols", lambda _q, limit: [])
    monkeypatch.setattr(
        symbol_api,
        "_upstox_symbols",
        lambda: ("TATACHEM", "TATACONSUM", "TATAMOTORS", "TCS"),
    )

    assert symbol_api._stock_results("tata", limit=3) == [
        {"symbol": "TATACHEM", "name": "NSE equity · Upstox"},
        {"symbol": "TATACONSUM", "name": "NSE equity · Upstox"},
        {"symbol": "TATAMOTORS", "name": "NSE equity · Upstox"},
    ]


def test_stock_search_merges_local_names_with_upstox_without_duplicates(monkeypatch):
    monkeypatch.setattr(
        symbol_api,
        "search_symbols",
        lambda _q, limit: [{"symbol": "INFY", "name": "Infosys Limited"}],
    )
    monkeypatch.setattr(
        symbol_api,
        "_upstox_symbols",
        lambda: ("INFIBEAM", "INFY", "INFY1"),
    )

    assert symbol_api._stock_results("inf", limit=3) == [
        {"symbol": "INFY", "name": "Infosys Limited"},
        {"symbol": "INFIBEAM", "name": "NSE equity · Upstox"},
        {"symbol": "INFY1", "name": "NSE equity · Upstox"},
    ]


def test_stock_search_survives_when_both_catalogues_are_unavailable(monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise RuntimeError("catalogue unavailable")

    monkeypatch.setattr(symbol_api, "search_symbols", unavailable)
    monkeypatch.setattr(symbol_api, "_upstox_symbols", unavailable)

    assert symbol_api._stock_results("SB", limit=15) == []
