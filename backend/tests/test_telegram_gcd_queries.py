from app.services.telegram_gcd_queries import (
    _command_from_update,
    _current_delivery_text,
    _freshness_message,
    _full_reply,
    _pre_cycle_delivery_text,
    _quick_reply,
    suggest_symbols,
)


def _candidate():
    return {
        "symbol": "RELIANCE",
        "stage": "READY_FOR_REVIEW",
        "priority": 92,
        "cycle": {
            "state": "UPCOMING",
            "anchor_date": "2026-10-19",
            "window_sessions": 15,
            "sample_years": 8,
            "win_rate_pct": 75,
            "average_return_pct": 5.25,
        },
        "seasonality": {"status": "ALIGNED"},
        "technical": {
            "daily": {"close": 1420.5, "cycle_alignment": "ALIGNED", "rsi14": 58.2},
            "weekly": {"cycle_alignment": "ALIGNED", "rsi14": 61.1},
        },
        "participation": {
            "delivery": {"trend": "RISING"},
            "pre_cycle_delivery": {"signal": "BUILDING", "avg_5d_pct": 54.2, "avg_15d_pct": 51.1, "avg_20d_pct": 48.4, "five_vs_20d": 1.12, "fifteen_vs_20d": 1.06},
            "volume": {"vs_own_20d": 1.3},
            "obv": {"trend": "RISING"},
            "reaction": {"label": "POSITIVE"},
        },
    }


def test_gcd_commands_require_an_exact_symbol_but_offer_close_choices():
    assert suggest_symbols("relians", ["RELIANCE", "RELIGARE", "TCS"]) == ["RELIANCE", "RELIGARE"]
    assert suggest_symbols("", ["RELIANCE"]) == []


def test_gcd_command_parser_handles_quick_full_and_safe_callback_choices():
    assert _command_from_update({"message": {"chat": {"id": 101}, "text": "/gcd reliance full"}}) == ("101", "RELIANCE", True, None)
    assert _command_from_update({"message": {"chat": {"id": 101}, "text": "/gcd RELIANCE"}}) == ("101", "RELIANCE", False, None)
    assert _command_from_update({"callback_query": {"id": "callback-1", "data": "gcd:q:RELIANCE", "message": {"chat": {"id": -202}}}}) == ("-202", "RELIANCE", False, "callback-1")
    assert _command_from_update({"message": {"chat": {"id": 101}, "text": "/gcd RELIANCE please"}}) is None
    assert _command_from_update({"message": {"chat": {"id": 101}, "text": "/help"}}) == ("101", "", False, None)


def test_quick_and_full_replies_show_exact_cycle_date_not_a_relative_countdown():
    quick = _quick_reply(_candidate(), "2026-10-13")
    full = _full_reply(_candidate(), "2026-10-13")
    assert "Start date: 2026-10-19" in quick
    assert "Last confirmed close: ₹1,420.50" in quick
    assert "Pre-cycle delivery: Building" in quick
    assert "Start date: 2026-10-19" in full
    assert "5D / 15D / 20D delivery: 54.2% / 51.1% / 48.4%" in full
    assert "Research only" in full


def test_stale_radar_message_never_presents_an_old_confirmation():
    message = _freshness_message({
        "message": "GCD confirmation is paused until refresh.",
        "data_as_of": "2026-10-12",
        "freshness": {"expected_market_date": "2026-10-13", "latest_price_date": "2026-10-13"},
    })
    assert "Expected completed market date: 2026-10-13" in message
    assert "Latest GCD Radar run: 2026-10-12" in message
    assert "No old cycle confirmation" in message


def test_missing_pre_cycle_delivery_explains_that_the_saved_batch_needs_refresh():
    assert _pre_cycle_delivery_text({}) == "Pending next completed GCD Radar refresh"
    assert _current_delivery_text({"trend": "FALLING", "avg_5d_pct": 36.2, "avg_20d_pct": 39.4}) == "Falling · 5D 36.2% / 20D 39.4%"
