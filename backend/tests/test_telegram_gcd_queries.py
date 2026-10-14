from app.services.telegram_gcd_queries import (
    _command_from_update,
    _current_delivery_text,
    _date,
    _freshness_message,
    _full_reply,
    _pre_cycle_delivery_text,
    _quick_reply,
    _request_from_update,
    _seasonality_reply,
    _returns_summary,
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
            "annual_results": [
                {"intended_return_pct": 4.1}, {"intended_return_pct": -1.2}, {"intended_return_pct": 7.5},
            ],
        },
        "seasonality": {"status": "ALIGNED", "months": [{"month_name": "Oct"}], "all_months": [
            {"month_name": "Jul", "years": 6, "positive_years": 5, "negative_years": 1, "win_rate_pct": 83.3, "average_return_pct": 4.2, "median_return_pct": 3.8, "best_return_pct": 11.0, "worst_return_pct": -1.0},
        ]},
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


def test_quick_and_full_replies_use_one_compact_date_format():
    quick = _quick_reply(_candidate(), "2026-10-13")
    full = _full_reply(_candidate(), "2026-10-13")
    assert "Start date: 19-10-26" in quick
    assert "Data through: 13-10-26" in quick
    assert "Last confirmed close: ₹1,420.50" in quick
    assert "Pre-cycle delivery: Building" in quick
    assert "Start date: 19-10-26" in full
    assert "5D / 15D / 20D delivery: 54.2% / 51.1% / 48.4%" in full
    assert "Research only" in full


def test_stale_radar_message_never_presents_an_old_confirmation():
    message = _freshness_message({
        "message": "GCD confirmation is paused until refresh.",
        "data_as_of": "2026-10-12",
        "freshness": {"expected_market_date": "2026-10-13", "latest_price_date": "2026-10-13"},
    })
    assert "Expected completed market date: 13-10-26" in message
    assert "Latest GCD Radar run: 12-10-26" in message
    assert "No old cycle confirmation" in message


def test_missing_pre_cycle_delivery_explains_that_the_saved_batch_needs_refresh():
    assert _pre_cycle_delivery_text({}) == "Pending next completed GCD Radar refresh"
    assert _current_delivery_text({"trend": "FALLING", "avg_5d_pct": 36.2, "avg_20d_pct": 39.4}) == "Falling · 5D 36.2% / 20D 39.4%"


def test_cycle_and_seasonality_history_keep_their_evidence_separate():
    candidate = _candidate()
    assert "Positive / Negative: 2 / 1" in _returns_summary(candidate["cycle"])
    seasonal = _seasonality_reply(candidate, "2026-10-13")
    assert "Historically favourable months" in seasonal
    assert "Jul: 83% win" in seasonal
    assert "Cycle History" not in seasonal


def test_all_telegram_dates_are_dd_mm_yy():
    assert _date("2026-10-13") == "13-10-26"
    assert _date("not-a-date") == "not-a-date"


def test_group_request_keeps_the_sender_identity_for_private_routing():
    request = _request_from_update({
        "message": {
            "chat": {"id": -100123, "type": "supergroup"},
            "from": {"id": 987654},
            "text": "/gcd RELIANCE",
        }
    })
    assert request is not None
    assert request["chat_id"] == "-100123"
    assert request["sender_id"] == "987654"
    assert request["kind"] == "gcd"


def test_bare_symbol_is_a_request_that_mode_rules_can_guard():
    request = _request_from_update({
        "message": {"chat": {"id": 987654, "type": "private"}, "from": {"id": 987654}, "text": "deepinds"}
    })
    assert request is not None
    assert request["kind"] == "symbol"
    assert request["symbol"] == "DEEPINDS"
