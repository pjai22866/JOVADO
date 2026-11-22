"""Delivery rules over the canonical NSE end-of-day cash series."""
from dataclasses import dataclass
from app.domains.delivery_settlement import delivery_regime, comparable_delivery_regime, T2T_SERIES
from decimal import Decimal
from functools import lru_cache
from typing import Callable

from app.domains.research_v2.calendar import SessionKind
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.domains.technical_screener.ohlc import reference_dates

HIGH_DELIVERY = 60
LOW_DELIVERY = 25
STOCKEZEE_LOW_DELIVERY = 30
HIGH_VOLUME = Decimal("1.5")
QUANTITY_SPIKE = Decimal("2")
STOCKEZEE_DELIVERY_AVERAGE = "stockezee_delivery_above_20d"
DELIVERY_ACTIVITY = "delivery_activity"


@dataclass(frozen=True)
class DeliveryCondition:
    id: str
    title: str
    group: str
    description: str
    required: tuple[str, ...]
    matches: Callable[[dict], bool]

    def card(self):
        return {key: getattr(self, key) for key in ("id", "title", "group", "description")}


DELIVERY_CONDITIONS = {
    condition.id: condition for condition in (
        DeliveryCondition("rising_3", "Delivery Rising (3 Days)", "Delivery Trend",
                          "Delivery percentage increased across the latest three consecutive regular trading sessions.",
                          ("rising_3",), lambda m: m["rising_3"]),
        DeliveryCondition("above_5d", "Delivery % Above 5-Day Avg", "Delivery Trend",
                          "Session delivery percentage is above the volume-weighted percentage of the prior five valid regular sessions.",
                          ("delivery_pct", "weighted_delivery_5"), lambda m: m["delivery_pct"] > m["weighted_delivery_5"]),
        DeliveryCondition("above_20d", "Delivery % Above 20-Day Avg", "Delivery Trend",
                          "Latest delivery percentage is above the average of the previous 20 sessions.",
                          ("delivery_pct", "avg_delivery_20"), lambda m: m["delivery_pct"] > m["avg_delivery_20"]),
        DeliveryCondition("high_delivery", "High Delivery %", "Delivery Activity",
                          f"Delivery is at least {HIGH_DELIVERY}% of traded shares.",
                          ("delivery_pct",), lambda m: m["delivery_pct"] >= HIGH_DELIVERY),
        DeliveryCondition("low_delivery", "Low Delivery %", "Delivery Activity",
                          f"Delivery is at most {LOW_DELIVERY}% of traded shares.",
                          ("delivery_pct",), lambda m: m["delivery_pct"] <= LOW_DELIVERY),
        DeliveryCondition("quantity_spike", "Delivery Quantity Spike", "Delivery Activity",
                          f"Delivery quantity is at least {QUANTITY_SPIKE}× its previous 20-session average.",
                          ("quantity_ratio",), lambda m: m["quantity_ratio"] >= QUANTITY_SPIKE),
        DeliveryCondition("high_volume_high_delivery", "High Vol + High Delivery", "Volume & Delivery",
                          f"Volume is at least {HIGH_VOLUME}× its previous 20-session average and delivery is at least {HIGH_DELIVERY}%.",
                          ("regular_volume_ratio", "delivery_pct"),
                          lambda m: m["regular_volume_ratio"] >= HIGH_VOLUME and m["delivery_pct"] >= HIGH_DELIVERY),
        DeliveryCondition("high_volume_low_delivery", "High Vol + Low Delivery", "Volume & Delivery",
                          f"Volume is at least {HIGH_VOLUME}× its previous 20-session average and delivery is at most {STOCKEZEE_LOW_DELIVERY}%.",
                          ("regular_volume_ratio", "delivery_pct"),
                          lambda m: m["regular_volume_ratio"] >= HIGH_VOLUME and m["delivery_pct"] <= STOCKEZEE_LOW_DELIVERY),
        DeliveryCondition("high_volume_below_20d", "High Vol + Delivery % Below 20-Day Avg", "Volume & Delivery",
                          f"Volume is at least {HIGH_VOLUME}× its previous 20-session average and delivery % is below its prior 20-session average.",
                          ("regular_volume_ratio", "delivery_pct", "weighted_delivery_20"),
                          lambda m: m["regular_volume_ratio"] >= HIGH_VOLUME and m["delivery_pct"] < m["weighted_delivery_20"]),
        DeliveryCondition("price_up_high_delivery", "Price Up + High Delivery", "Price & Delivery",
                          f"Price closed above the previous session’s close and delivery is at least {HIGH_DELIVERY}%.",
                          ("change_pct", "delivery_pct"), lambda m: m["change_pct"] > 0 and m["delivery_pct"] >= HIGH_DELIVERY),
        DeliveryCondition("price_down_high_delivery", "Price Down + High Delivery", "Price & Delivery",
                          f"Price closed below the previous session’s close and delivery is at least {HIGH_DELIVERY}%.",
                          ("change_pct", "delivery_pct"), lambda m: m["change_pct"] < 0 and m["delivery_pct"] >= HIGH_DELIVERY),
        DeliveryCondition("stockezee_low_delivery", "StockeZee Low Delivery %",
                          "StockeZee Compatibility", f"Daily delivery percentage is at most {STOCKEZEE_LOW_DELIVERY}%.",
                          ("delivery_pct",), lambda m: m["delivery_pct"] <= STOCKEZEE_LOW_DELIVERY),
        DeliveryCondition("stockezee_quantity_spike", "Delivery Quantity Spike",
                          "Delivery Activity", "Deliverable shares are at least 1.5× their average over the prior 20 valid regular sessions.",
                          ("regular_quantity_ratio",), lambda m: m["regular_quantity_ratio"] >= HIGH_VOLUME),
        DeliveryCondition(STOCKEZEE_DELIVERY_AVERAGE, "Delivery % Above 20-Day Avg",
                          "Delivery Trend", "Delivery % exceeds the volume-weighted percentage of the prior 20 valid regular sessions.",
                          ("delivery_pct", "weighted_delivery_20"),
                          lambda m: m["delivery_pct"] > m["weighted_delivery_20"]),
        DeliveryCondition(DELIVERY_ACTIVITY, "Delivery Activity", "Delivery Trend",
                          "Delivery quantity at least 1.5× or Delivery % above its weighted 20-session baseline.",
                          ("delivery_pct", "weighted_delivery_20"),
                          lambda m: (m["regular_quantity_ratio"] or 0) >= HIGH_VOLUME
                          or m["delivery_pct"] > m["weighted_delivery_20"]),
    )
}

INPUT_LABELS = {
    "delivery_pct": "latest delivery percentage",
    "rising_3": "three consecutive regular-session delivery observations",
    "avg_delivery_5": "prior five-session delivery average",
    "avg_delivery_20": "prior 20-session delivery average",
    "weighted_delivery_5": "5 valid prior regular-session delivery records",
    "weighted_delivery_20": "20 valid prior regular-session delivery records",
    "quantity_ratio": "latest delivery quantity and a positive 20-session baseline",
    "regular_quantity_ratio": "latest delivery quantity and 20 valid prior regular-session delivery records",
    "volume_ratio": "latest traded volume and 20 prior traded volumes",
    "regular_volume_ratio": "latest traded volume and 20 valid prior regular-session delivery records",
    "change_pct": "latest and previous closing prices",
}


def _decimal(value):
    if value is None:
        return None
    result = Decimal(str(value))
    return result if result.is_finite() else None


def _close(row):
    value = _decimal(row.close) if row is not None else None
    return value if value is not None and value > 0 else None


def _volume(row):
    value = _decimal(row.volume) if row is not None else None
    return value if value is not None and value > 0 else None


def _delivery(row):
    value = _decimal(row.deliv_pct) if _volume(row) is not None else None
    return value if value is not None and 0 <= value <= 100 else None


def _deliverable_quantity(row):
    volume = _volume(row)
    if volume is None:
        return None, False
    quantity = _decimal(getattr(row, "deliv_qty", None))
    if quantity is not None and 0 <= quantity <= volume:
        return Decimal(quantity), True
    pct = _delivery(row)
    return (volume * pct / 100 if pct is not None else None), False



def _average(values, length):
    if len(values) != length or None in values:
        return None
    return sum(values, Decimal(0)) / length


def _ratio(value, baseline):
    return value / baseline if value is not None and baseline is not None and baseline > 0 else None


@lru_cache(maxsize=64)
def regular_delivery_dates(target):
    try:
        prior = set(reference_dates(target, 45))
        return tuple(sorted(
            session.trading_date for year in {day.year for day in prior}
            for session in build_nse_capital_market_calendar(year).sessions
            if session.kind == SessionKind.REGULAR and session.trading_date in prior
        ))
    except ValueError:
        return ()


def weighted_delivery_average(rows, window):
    """Fixed session window; prefer exact shares and never skip a hole."""
    recent = list(rows)[-window:]
    if len(recent) != window or not comparable_delivery_regime(recent):
        return None
    quantities = [_deliverable_quantity(row)[0] for row in recent]
    volumes = [_volume(row) for row in recent]
    if any(q is None or v is None for q, v in zip(quantities, volumes)):
        return None
    return sum(quantities, Decimal(0)) * 100 / sum(volumes, Decimal(0))


def regular_delivery_metrics(latest, prior_rows):
    """Use the same prior regular sessions for each weighted delivery window."""
    # Preserve calendar slots: an unpublished session is not an older observation.
    rows = list(prior_rows)[-20:]
    observations = []
    for row in rows:
        quantity, exact = _deliverable_quantity(row)
        observations.append((_volume(row), quantity, exact))
    weighted = {}
    for window in (5, 10, 15, 20):
        weighted[f"weighted_delivery_{window}"] = weighted_delivery_average(rows, window)
    pct = _delivery(latest)
    volume = _volume(latest)
    quantity, exact = _deliverable_quantity(latest)
    baseline = weighted["weighted_delivery_20"]
    regime_comparable = comparable_delivery_regime([*rows, latest]) and not (latest is not None and hasattr(latest,"series") and delivery_regime(latest)=="UNKNOWN")
    avg_quantity = avg_volume = None
    if len(observations) == 20 and regime_comparable:
        if all(v is not None for v, _, _ in observations):
            avg_volume = sum(v for v, _, _ in observations) / 20
        if all(q is not None for _, q, _ in observations):
            avg_quantity = sum(q for _, q, _ in observations) / 20
    return {
        **weighted,
        "regular_delivery_observations": sum(q is not None for _, q, _ in observations),
        "official_prior_delivery_observations": sum(exact for _, _, exact in observations),
        "session_delivery_quantity": quantity,
        "session_delivery_quantity_source": ("NSE" if exact else "ESTIMATED") if quantity is not None else None,
        "regular_average_volume": avg_volume,
        "regular_average_quantity": avg_quantity,
        "delivery_regime": delivery_regime(latest),
        "series": getattr(latest, "series", None) if latest is not None else None,
        "regime_comparable": regime_comparable,
        "delivery_pct_ratio": _ratio(pct, baseline) if delivery_regime(latest) != "T2T" and regime_comparable else None,
        "regular_quantity_ratio": _ratio(quantity, avg_quantity),
        "regular_volume_ratio": _ratio(volume, avg_volume),
    }


def evaluate_delivery(condition, rows, *, regular_history=(), regular_signal_session=True):
    """Rows follow exchange dates. A missing symbol/session is an explicit hole."""
    latest = rows[-1]
    previous = rows[-2] if len(rows) > 1 else None
    close, prev_close = _close(latest), _close(previous)
    volumes = [_volume(row) for row in rows]
    delivery = [_delivery(row) for row in rows]
    quantities = [
        volume * pct / 100 if volume is not None and pct is not None else None
        for volume, pct in zip(volumes, delivery)
    ]
    recent = delivery[-4:]
    rising = None
    if condition.id == "rising_3":
        recent = [_delivery(row) for row in regular_history[-2:]]
        if regular_signal_session:
            recent.append(delivery[-1])
        if len(recent) == 3 and None not in recent:
            rising = recent[0] < recent[1] < recent[2]
    change = _ratio(close, prev_close)
    metrics = {
        "close": close,
        "prev_close": prev_close,
        "change_pct": (change - 1) * 100 if change is not None else None,
        "delivery_pct": delivery[-1],
        "volume": volumes[-1],
        "delivery_quantity": _deliverable_quantity(latest)[0],
        "avg_delivery_5": None,
        "avg_delivery_20": None,
        "volume_ratio": _ratio(volumes[-1], _average(volumes[-21:-1], 20)),
        "quantity_ratio": None,
        "rising_3": rising,
    }
    metrics.update(regular_delivery_metrics(latest, regular_history))
    metrics["avg_delivery_5"] = metrics["weighted_delivery_5"]
    metrics["avg_delivery_20"] = metrics["weighted_delivery_20"]
    metrics["quantity_ratio"] = metrics["regular_quantity_ratio"]
    percentage_rule = condition.id not in {"quantity_spike", "stockezee_quantity_spike"}
    missing = [INPUT_LABELS[key] for key in condition.required if metrics[key] is None]
    status = "DATA_REQUIRED" if missing else "MATCH" if condition.matches(metrics) else "NO_MATCH"
    reason = f"Missing {', '.join(missing)}." if missing else None
    if percentage_rule and latest is not None and hasattr(latest,"series") and delivery_regime(latest) == "UNKNOWN":
        status, reason = "DATA_REQUIRED", "Dated NSE settlement series is unavailable; percentage-strength confirmation is pending."
    elif percentage_rule and delivery_regime(latest) == "T2T":
        status, reason = "DATA_REQUIRED", "T2T mandatory delivery: percentage-based accumulation filters are not applicable; inspect quantity and volume."
    elif percentage_rule and not metrics["regime_comparable"]:
        status, reason = "DATA_REQUIRED", "Delivery settlement series changed or T2T history is incomplete; comparable baseline pending."
    return {
        **{key: float(value) if isinstance(value, Decimal) else value for key, value in metrics.items() if key != "rising_3"},
        "recent_delivery": [float(value) if value is not None else None for value in recent],
        "status": status,
        "reason": reason,
    }
