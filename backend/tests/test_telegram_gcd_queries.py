from app.services.telegram_gcd_queries import (
    _command_from_update,
    _current_delivery_text,
    _date,
    _freshness_message,
    _full_reply,
    _pre_cycle_delivery_text,
    _quick_reply,
    _research_verdict,
    _request_from_update,
    _seasonality_reply,
    _returns_summary,
    _group_private_result_markup,
    _group_mode_started_message,
    _private_setup_message,
    _planner_messages,
    _seasonality_confidence,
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
        "validation": {"status": "VALIDATED", "test_years": 2, "test_win_rate_pct": 100.0},
        "risk_profile": {"status": "CONTAINED", "median_adverse_pct": 3.2, "worst_adverse_pct": 7.4},
        "market_regime": {"overall": "SUPPORTIVE", "market": {"status": "SUPPORTIVE"}, "sector": {"status": "NEUTRAL"}},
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


def test_gcd_commands_offer_only_transparent_local_symbol_choices():
    assert suggest_symbols("reli", ["RELIANCE", "RELIGARE", "TCS"]) == ["RELIANCE", "RELIGARE"]
    assert suggest_symbols("relians", ["RELIANCE", "RELIGARE", "TCS"]) == []
    assert suggest_symbols("", ["RELIANCE"]) == []


def test_gcd_command_parser_handles_quick_full_and_safe_callback_choices():
    assert _command_from_update({"message": {"chat": {"id": 101}, "text": "/gcd reliance full"}}) == ("101", "RELIANCE", True, None)
    assert _command_from_update({"message": {"chat": {"id": 101}, "text": "/gcd RELIANCE"}}) == ("101", "RELIANCE", False, None)
    assert _command_from_update({"callback_query": {"id": "callback-1", "data": "gcd:q:RELIANCE", "message": {"chat": {"id": -202}}}}) == ("-202", "RELIANCE", False, "callback-1")
    assert _command_from_update({"message": {"chat": {"id": 101}, "text": "/gcd RELIANCE please"}}) is None
    assert _command_from_update({"message": {"chat": {"id": 101}, "text": "/help"}}) == ("101", "", False, None)


def test_plain_seasonality_commands_are_supported_but_old_filter_buttons_are_ignored():
    mode = _request_from_update({
        "message": {"chat": {"id": 101, "type": "private"}, "from": {"id": 101}, "text": "/seasonality"}
    })
    assert mode is not None
    assert mode["kind"] == "seasonality"
    assert mode["symbol"] == ""
    direct = _request_from_update({
        "message": {"chat": {"id": 101, "type": "private"}, "from": {"id": 101}, "text": "/seasonality reliance detail"}
    })
    assert direct is not None
    assert direct["kind"] == "seasonality"
    assert direct["symbol"] == "RELIANCE"
    assert direct["view"] == "detail"
    plan = _request_from_update({
        "message": {"chat": {"id": 101, "type": "private"}, "from": {"id": 101}, "text": "/seasonality plan"}
    })
    assert plan is not None
    assert plan["kind"] == "seasonality_plan"
    assert plan["scope"] == "LIQUID"
    all_history = _request_from_update({
        "message": {"chat": {"id": 101, "type": "private"}, "from": {"id": 101}, "text": "/seasonality plan all"}
    })
    assert all_history is not None
    assert all_history["kind"] == "seasonality_plan"
    assert all_history["scope"] == "ALL"
    focus = _request_from_update({
        "message": {"chat": {"id": 101, "type": "private"}, "from": {"id": 101}, "text": "/seasonality plan focus"}
    })
    assert focus is not None
    assert focus["scope"] == "FOCUS"
    assert _request_from_update({
        "callback_query": {
            "id": "callback-1", "data": "sea:show", "from": {"id": 101},
            "message": {"message_id": 77, "chat": {"id": 101, "type": "private"}},
        }
    }) is None


def test_seasonality_confidence_does_not_paint_a_weak_positive_average_green():
    assert _seasonality_confidence({"years": 9, "avg_return": 0.05, "median_return": -0.8, "win_rate": 40}) == ("🟡", "Mixed")
    assert _seasonality_confidence({"years": 9, "avg_return": 1.8, "median_return": 0.7, "win_rate": 67}) == ("🟢", "Strong")
    assert _seasonality_confidence({"years": 2, "avg_return": 8, "median_return": 6, "win_rate": 100}) == ("⚪", "History building")


def test_quick_and_full_replies_use_one_compact_date_format():
    quick = _quick_reply(_candidate(), "2026-10-13")
    full = _full_reply(_candidate(), "2026-10-13")
    assert "Start date: 19-10-26" in quick
    assert "Data through: 13-10-26" in quick
    assert "Last confirmed close: ₹1,420.50" in quick
    assert "Pre-cycle delivery: Building" in quick
    assert "Held-out validation: 🟢 Validated" in quick
    assert "Market regime: 🟢 Supportive" in quick
    assert "Start date: 19-10-26" in full
    assert "5D / 15D / 20D delivery: 54.2% / 51.1% / 48.4%" in full
    assert "Held-out validation: 🟢 Validated" in full
    assert "Market / Sector regime: Supportive / Neutral" in full
    assert "▸ VERDICT: 🟢 REVIEW READY — validated cycle; Seasonality, Daily/Weekly and participation support it." in full
    assert "Research only" in full


def test_full_research_verdict_stays_factual_and_never_becomes_a_trade_call():
    candidate = _candidate()
    assert _research_verdict(candidate) == "🟢 REVIEW READY — validated cycle; Seasonality, Daily/Weekly and participation support it."

    candidate["stage"] = "WATCH_CLOSELY"
    assert _research_verdict(candidate) == "🟡 WATCH CLOSELY — historical cycle exists, but current confirmation is mixed."

    candidate["stage"] = "CYCLE_ONLY"
    assert _research_verdict(candidate) == "🔴 CYCLE ONLY — historical cycle exists, but current confirmation is insufficient."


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
    assert "TradON • SEASONALITY CHECK" in seasonal
    assert "▸ SEASONAL EDGE" in seasonal
    assert "Historical result: 🟢 +4.20% avg · 83% win" in seasonal
    assert "▸ CURRENT CONFIRMATION" in seasonal
    assert "Delivery & OBV: 🟢 Rising / 🟢 Rising" in seasonal
    assert "As on 13-10-26" in seasonal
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


def test_monthly_planner_keeps_threshold_groups_and_flow_as_visible_context(monkeypatch):
    def candidate(symbol, average, win_rate, *, fno=False, turnover=20_000_000):
        return {
            "symbol": symbol,
            "avg_return": average,
            "median_return": average,
            "win_rate": win_rate,
            "years": 6,
            "price": {"close": 100},
            "delivery": {
                "baseline_trend": "RISING", "obv": {"trend": "RISING"},
                "liquidity": {"avg_turnover_20d": turnover},
            },
            "gcd": {"state": "UPCOMING", "days_to_window": 7},
            "fno": {"eligible": fno},
        }

    monkeypatch.setattr(
        "app.services.telegram_gcd_queries.get_monthly_seasonality_universe",
        lambda _month, min_years: {
            "month_name": "Nov", "history_through": "2026-10-31",
            "matches": [
                candidate("EIGHTY", 8.5, 83), candidate("SEVENTY", 5.2, 75),
                candidate("SIXTY", 2.1, 67), candidate("REFERENCE", 1.0, 55),
                candidate("BEARFNO", -4.0, 30, fno=True),
            ],
        },
    )
    messages = _planner_messages(target_month=11)
    rendered = "\n".join(messages)
    assert "80%+ positive: 1" in messages[0]
    assert "70–79% positive: 1" in messages[0]
    assert "60–69% positive: 1" in messages[0]
    assert "EIGHTY" in rendered and "SEVENTY" in rendered and "SIXTY" in rendered
    assert "REFERENCE" in rendered
    assert "BEARFNO" not in rendered
    assert "Flow 🟢D / 🟢O" in rendered
    assert "Liquid ₹1Cr+ working stocks: 4" in messages[0]
    assert "Showing: 4 of 4 in this view." in messages[0]

    low_liquidity = _planner_messages(target_month=11, scope="LOWLIQ")
    assert "Showing: 0 of 0 in this view." in low_liquidity[0]
    bearish = _planner_messages(target_month=11, scope="BEARISH")
    assert "BEARFNO" in "\n".join(bearish)
    focus = _planner_messages(target_month=11, scope="FOCUS")
    focus_rendered = "\n".join(focus)
    assert "⭐ FOCUS NOW" in focus_rendered
    assert "EIGHTY" in focus_rendered
    assert "✅ Seasonal + liquidity + flow + timing" in focus_rendered


def test_group_replies_explain_next_step_without_disclosing_research():
    assert "Type one stock symbol here" in _group_mode_started_message()
    assert "Only you can open your result" in _group_mode_started_message()
    assert "One-time setup" in _private_setup_message()


def test_group_private_result_callback_is_member_bound_and_contains_no_symbol():
    markup = _group_private_result_markup("gp_0123456789abcdef")
    assert markup["inline_keyboard"][0][0]["callback_data"] == "gcd:p:gp_0123456789abcdef:q"
    request = _request_from_update({
        "callback_query": {
            "id": "callback-1", "data": "gcd:p:gp_0123456789abcdef:s",
            "from": {"id": 987654},
            "message": {"chat": {"id": -100123, "type": "supergroup"}},
        }
    })
    assert request is not None
    assert request["kind"] == "private_group_result"
    assert request["query_id"] == "gp_0123456789abcdef"
    assert request["view"] == "s"
    assert request["symbol"] == ""
