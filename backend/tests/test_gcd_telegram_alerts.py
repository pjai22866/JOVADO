from datetime import date

from app.services.telegram_alerts import (
    _compose_active_priority,
    _compose_gcd_digest,
    _core_gcd,
    _fully_aligned,
    _participation,
    gcd_policy_payload,
)


def _candidate() -> dict:
    return {
        "symbol": "TEXINFRA",
        "sector": "Industrials",
        "industry": "Infrastructure",
        "stage": "READY_FOR_REVIEW",
        "cycle": {
            "direction": "bullish",
            "anchor_date": "2026-10-20",
            "cycle_id": "1020-bullish",
            "window_sessions": 15,
            "sample_years": 6,
            "win_rate_pct": 83.3,
        },
        "seasonality": {"status": "ALIGNED"},
        "validation": {"status": "VALIDATED", "test_years": 2, "test_win_rate_pct": 100.0},
        "risk_profile": {"status": "CONTAINED"},
        "market_regime": {"overall": "SUPPORTIVE"},
        "technical": {
            "daily": {"cycle_alignment": "ALIGNED"},
            "weekly": {"cycle_alignment": "ALIGNED"},
        },
        "participation": {
            "obv": {"trend": "RISING", "divergence": "NONE"},
            "volume": {"vs_own_20d": 1.22},
            "delivery": {"trend": "RISING", "avg_5d_pct": 54.0, "avg_20d_pct": 46.0},
            "reaction": {"label": "ACCUMULATION"},
        },
    }


def test_gcd_high_conviction_gate_requires_core_alignment_and_participation():
    candidate = _candidate()
    assert _core_gcd(candidate)
    assert _fully_aligned(candidate)
    assert _participation(candidate) == (4, False)

    candidate["participation"]["reaction"]["label"] = "DISTRIBUTION"
    positives, negative = _participation(candidate)
    assert positives == 3
    assert negative is True


def test_gcd_active_message_has_evidence_but_no_trade_levels_or_private_data():
    message = _compose_active_priority(_candidate(), date(2026, 10, 13))
    assert "TEXINFRA — Bullish cycle active" in message
    assert "Expected window: 20-10-26 onwards · 15 trading sessions" in message
    assert "Delivery: 🟢 Rising" in message
    assert "OBV: 🟢 Rising" in message
    assert "Held-out validation: 🟢 Validated" in message
    assert "Market regime: 🟢 Supportive" in message
    assert "Theme: Industrials · Infrastructure" in message
    assert "quantity" not in message.lower()
    assert "p&l" not in message.lower()
    assert "stop loss" not in message.lower()
    assert "₹" not in message


def test_gcd_digest_highlights_shared_sector_and_industry_without_hiding_rows():
    first = _candidate()
    second = _candidate() | {"symbol": "ROADBUILD"}
    third = _candidate() | {"symbol": "MEDICARE", "sector": "Healthcare", "industry": "Hospitals"}

    message = _compose_gcd_digest("Upcoming GCD Cycles", [first, second, third], date(2026, 10, 13), "Review the live chart.")

    assert "SECTOR CLUSTER · Industrials · 2 stocks" in message
    assert "Industry cluster · Infrastructure · 2 stocks" in message
    assert "TEXINFRA" in message
    assert "ROADBUILD" in message
    assert "MEDICARE" in message
    assert "starts 20-10-26" in message
    assert "Data as of: 13-10-26" in message


def test_gcd_policy_defaults_to_paused_and_describes_calendar_schedule():
    payload = gcd_policy_payload(None)
    assert payload["enabled"] is False
    assert "final 7 calendar days" in payload["schedule"]["monthly_plan"]
    assert "5 years" in payload["gate"]["historical_evidence"]
    assert "held-out validation" in payload["gate"]["historical_evidence"]
