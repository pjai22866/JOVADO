"""Shared previous-session and futures change policy for Home and Research."""
from datetime import date, timedelta
from app.domains.option_metrics import decimal_number


def previous_exchange_session(day):
    from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
    candidate = date.fromisoformat(str(day)[:10]) - timedelta(days=1)
    try:
        for _ in range(14):
            if build_nse_capital_market_calendar(candidate.year).session_for(candidate):
                return candidate
            candidate -= timedelta(days=1)
    except ValueError:
        pass
    return None


def futures_changes(price, previous_price, oi, previous_oi):
    """Classify before display rounding; never turn missing references into 0%."""
    from app.domains.research_v2.fno_context import _positioning, DEFAULT_FNO_CONTEXT_CONFIG
    values = [decimal_number(value) for value in (price, previous_price, oi, previous_oi)]
    if any(value is None for value in values):
        return {"price_change_pct": None, "oi_change_pct": None, "group": "UNAVAILABLE"}
    price, previous_price, oi, previous_oi = values
    if price <= 0 or previous_price <= 0 or oi < 0 or previous_oi <= 0:
        return {"price_change_pct": None, "oi_change_pct": None, "group": "UNAVAILABLE"}
    price_change = float((price / previous_price - 1) * 100)
    oi_change = float((oi / previous_oi - 1) * 100)
    return {"price_change_pct": round(price_change, 3), "oi_change_pct": round(oi_change, 3),
            "group": _positioning(price_change, oi_change, DEFAULT_FNO_CONTEXT_CONFIG).value}
