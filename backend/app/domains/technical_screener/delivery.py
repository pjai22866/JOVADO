"""Delivery rules over the canonical NSE end-of-day cash series."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

HIGH_DELIVERY = 60
LOW_DELIVERY = 25
HIGH_VOLUME = Decimal("1.5")
QUANTITY_SPIKE = Decimal("2")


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
                          "Delivery percentage rose on each of the last three sessions, using four consecutive observations.",
                          ("rising_3",), lambda m: m["rising_3"]),
        DeliveryCondition("above_5d", "Delivery % Above 5-Day Avg", "Delivery Trend",
                          "Latest delivery percentage is above the average of the previous five sessions.",
                          ("delivery_pct", "avg_delivery_5"), lambda m: m["delivery_pct"] > m["avg_delivery_5"]),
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
                          f"Estimated delivery quantity is at least {QUANTITY_SPIKE}× its previous 20-session average.",
                          ("quantity_ratio",), lambda m: m["quantity_ratio"] >= QUANTITY_SPIKE),
        DeliveryCondition("high_volume_high_delivery", "High Vol + High Delivery", "Volume & Delivery",
                          f"Volume is at least {HIGH_VOLUME}× its previous 20-session average and delivery is at least {HIGH_DELIVERY}%.",
                          ("volume_ratio", "delivery_pct"),
                          lambda m: m["volume_ratio"] >= HIGH_VOLUME and m["delivery_pct"] >= HIGH_DELIVERY),
        DeliveryCondition("high_volume_low_delivery", "High Vol + Low Delivery", "Volume & Delivery",
                          f"Volume is at least {HIGH_VOLUME}× its previous 20-session average and delivery is at most {LOW_DELIVERY}%.",
                          ("volume_ratio", "delivery_pct"),
                          lambda m: m["volume_ratio"] >= HIGH_VOLUME and m["delivery_pct"] <= LOW_DELIVERY),
        DeliveryCondition("high_volume_below_20d", "High Vol + Delivery % Below 20-Day Avg", "Volume & Delivery",
                          f"Volume is at least {HIGH_VOLUME}× its previous 20-session average and delivery % is below its prior 20-session average.",
                          ("volume_ratio", "delivery_pct", "avg_delivery_20"),
                          lambda m: m["volume_ratio"] >= HIGH_VOLUME and m["delivery_pct"] < m["avg_delivery_20"]),
        DeliveryCondition("price_up_high_delivery", "Price Up + High Delivery", "Price & Delivery",
                          f"Price closed above the previous session’s close and delivery is at least {HIGH_DELIVERY}%.",
                          ("change_pct", "delivery_pct"), lambda m: m["change_pct"] > 0 and m["delivery_pct"] >= HIGH_DELIVERY),
        DeliveryCondition("price_down_high_delivery", "Price Down + High Delivery", "Price & Delivery",
                          f"Price closed below the previous session’s close and delivery is at least {HIGH_DELIVERY}%.",
                          ("change_pct", "delivery_pct"), lambda m: m["change_pct"] < 0 and m["delivery_pct"] >= HIGH_DELIVERY),
        DeliveryCondition("stockezee_low_delivery", "StockeZee Low Delivery %",
                          "StockeZee Compatibility", "Daily delivery percentage is at most 30%.",
                          ("delivery_pct",), lambda m: m["delivery_pct"] <= 30),
        DeliveryCondition("stockezee_quantity_spike", "StockeZee Delivery Quantity Spike",
                          "StockeZee Compatibility", "Estimated delivery quantity is at least 1.5× its prior 20-session average.",
                          ("quantity_ratio",), lambda m: m["quantity_ratio"] >= Decimal("1.5")),
    )
}

INPUT_LABELS = {
    "delivery_pct": "latest delivery percentage",
    "rising_3": "four consecutive delivery observations",
    "avg_delivery_5": "prior five-session delivery average",
    "avg_delivery_20": "prior 20-session delivery average",
    "quantity_ratio": "latest delivery quantity and a positive 20-session baseline",
    "volume_ratio": "latest traded volume and 20 prior traded volumes",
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
    return row.volume if row is not None and row.volume is not None and row.volume > 0 else None


def _delivery(row):
    value = _decimal(row.deliv_pct) if _volume(row) is not None else None
    return value if value is not None and 0 <= value <= 100 else None


def _average(values, length):
    if len(values) != length or None in values:
        return None
    return sum(values, Decimal(0)) / length


def _ratio(value, baseline):
    return value / baseline if value is not None and baseline is not None and baseline > 0 else None


def evaluate_delivery(condition, rows):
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
    rising = all(older < newer for older, newer in zip(recent, recent[1:])) if len(recent) == 4 and None not in recent else None
    change = _ratio(close, prev_close)
    metrics = {
        "close": close,
        "prev_close": prev_close,
        "change_pct": (change - 1) * 100 if change is not None else None,
        "delivery_pct": delivery[-1],
        "volume": volumes[-1],
        "delivery_quantity": quantities[-1],
        "avg_delivery_5": _average(delivery[-6:-1], 5),
        "avg_delivery_20": _average(delivery[-21:-1], 20),
        "volume_ratio": _ratio(volumes[-1], _average(volumes[-21:-1], 20)),
        "quantity_ratio": _ratio(quantities[-1], _average(quantities[-21:-1], 20)),
        "rising_3": rising,
    }
    missing = [INPUT_LABELS[key] for key in condition.required if metrics[key] is None]
    status = "DATA_REQUIRED" if missing else "MATCH" if condition.matches(metrics) else "NO_MATCH"
    reason = f"Missing {', '.join(missing)}." if missing else None
    return {
        **{key: float(value) if isinstance(value, Decimal) else value for key, value in metrics.items() if key != "rising_3"},
        "recent_delivery": [float(value) if value is not None else None for value in recent],
        "status": status,
        "reason": reason,
    }
