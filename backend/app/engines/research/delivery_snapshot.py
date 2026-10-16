"""One dated Delivery Snapshot shared by Research, GCD and Seasonality.

The database row in ``india.prices`` remains the source of truth.  This
module only normalises the common rolling windows and freshness information,
so product surfaces cannot quietly show conflicting delivery readings for the
same completed NSE session.
"""
from __future__ import annotations

import pandas as pd


_RISING_RATIO = 1.05
_FALLING_RATIO = 0.95


def _number(value: object, digits: int = 2) -> float | None:
    if value is None or pd.isna(value):
        return None
    return round(float(value), digits)


def _date_label(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    return pd.Timestamp(value).date().isoformat()


def _trend(ratio: float | None, *, minimum_observations: int) -> str:
    if ratio is None or minimum_observations < 20:
        return "INSUFFICIENT_HISTORY"
    if ratio > _RISING_RATIO:
        return "RISING"
    if ratio < _FALLING_RATIO:
        return "FALLING"
    return "STABLE"


def _volume_label(ratio: float | None) -> str:
    if ratio is None:
        return "UNAVAILABLE"
    if ratio >= 1.5:
        return "SPIKE"
    if ratio <= 0.7:
        return "DRY"
    return "NORMAL"


def build_delivery_snapshot(history: pd.DataFrame) -> dict:
    """Build the canonical delivery/participation view from dated price rows.

    ``history`` must contain the locally stored daily NSE fields used across
    JOVADO: DATE, close, volume and (when published) deliv_pct.  The snapshot
    intentionally exposes both historical semantics already used by the app:

    * ``baseline_trend``: recent 5D delivery versus own 20D baseline (GCD).
    * ``short_trend``: recent 5D delivery versus the prior 15D (Delivery tab).

    Keeping both named prevents a vague single "trend" from being interpreted
    differently on separate pages.
    """
    required = {"DATE", "close", "volume"}
    if history.empty or not required.issubset(history.columns):
        return _unavailable_snapshot("No imported daily price history is stored for this symbol.")

    prices = history.copy()
    prices["DATE"] = pd.to_datetime(prices["DATE"], errors="coerce")
    prices = prices.dropna(subset=["DATE"]).sort_values("DATE").reset_index(drop=True)
    if prices.empty:
        return _unavailable_snapshot("No valid dated daily price history is stored for this symbol.")

    price_as_of = _date_label(prices["DATE"].iloc[-1])
    if "deliv_pct" not in prices.columns:
        return _unavailable_snapshot(
            "No imported NSE delivery percentage is stored for this symbol.",
            price_data_as_of=price_as_of,
        )

    deliveries = prices.dropna(subset=["deliv_pct"]).copy().reset_index(drop=True)
    if deliveries.empty:
        return _unavailable_snapshot(
            "No imported NSE delivery percentage is stored for this symbol.",
            price_data_as_of=price_as_of,
        )

    deliveries["deliv_pct"] = pd.to_numeric(deliveries["deliv_pct"], errors="coerce")
    deliveries = deliveries.dropna(subset=["deliv_pct"]).reset_index(drop=True)
    if deliveries.empty:
        return _unavailable_snapshot(
            "No valid imported NSE delivery percentage is stored for this symbol.",
            price_data_as_of=price_as_of,
        )

    delivery_as_of = _date_label(deliveries["DATE"].iloc[-1])
    is_fresh = delivery_as_of == price_as_of
    average = lambda days: float(deliveries["deliv_pct"].tail(days).mean())
    today = float(deliveries["deliv_pct"].iloc[-1])
    avg_5d = average(5)
    avg_15d = average(15)
    avg_20d = average(20)
    avg_21d = average(21)
    prior_15d = float(deliveries["deliv_pct"].iloc[-20:-5].mean()) if len(deliveries) >= 20 else None
    five_vs_20d = avg_5d / avg_20d if avg_20d > 0 else None
    fifteen_vs_20d = avg_15d / avg_20d if avg_20d > 0 else None
    five_vs_prior_15d = avg_5d / prior_15d if prior_15d and prior_15d > 0 else None
    above_baseline_days_15 = int((deliveries["deliv_pct"].tail(15) >= avg_20d).sum()) if len(deliveries) >= 20 else None

    recent_prices = prices.tail(21).copy()
    latest = recent_prices.iloc[-1]
    volume_baseline = recent_prices.iloc[:-1]
    current_volume = _number(pd.to_numeric(latest["volume"], errors="coerce"), 0)
    avg_volume_20d = _number(pd.to_numeric(volume_baseline["volume"], errors="coerce").mean(), 0) if not volume_baseline.empty else None
    volume_ratio = current_volume / avg_volume_20d if current_volume is not None and avg_volume_20d else None
    current_turnover = _number(float(latest["close"]) * float(latest["volume"]), 0) if pd.notna(latest["close"]) and pd.notna(latest["volume"]) else None
    turnover_series = pd.to_numeric(volume_baseline["close"], errors="coerce") * pd.to_numeric(volume_baseline["volume"], errors="coerce")
    avg_turnover_20d = _number(turnover_series.mean(), 0) if not volume_baseline.empty else None

    return {
        "status": "READY" if is_fresh else "STALE",
        "reason": None if is_fresh else "Latest delivery date does not match the latest completed local price date.",
        "price_data_as_of": price_as_of,
        "data_as_of": delivery_as_of,
        "observations": int(len(deliveries)),
        "today_pct": _number(today),
        "avg_5d_pct": _number(avg_5d),
        "avg_15d_pct": _number(avg_15d),
        "avg_20d_pct": _number(avg_20d),
        "avg_21d_pct": _number(avg_21d),
        "vs_own_20d": _number(today / avg_20d if avg_20d > 0 else None),
        "five_vs_20d": _number(five_vs_20d),
        "fifteen_vs_20d": _number(fifteen_vs_20d),
        "five_vs_prior_15d": _number(five_vs_prior_15d),
        "baseline_trend": _trend(five_vs_20d, minimum_observations=len(deliveries)),
        "short_trend": _trend(five_vs_prior_15d, minimum_observations=len(deliveries)),
        "above_baseline_days_15": above_baseline_days_15,
        "volume": {
            "today": current_volume,
            "avg_20d": avg_volume_20d,
            "vs_own_20d": _number(volume_ratio),
            "label": _volume_label(volume_ratio),
        },
        "liquidity": {
            "today_turnover": current_turnover,
            "avg_turnover_20d": avg_turnover_20d,
        },
        "sparkline": [
            {"date": _date_label(row.DATE), "deliv_pct": _number(row.deliv_pct)}
            for row in deliveries.tail(20).itertuples(index=False)
        ],
    }


def _unavailable_snapshot(reason: str, *, price_data_as_of: str | None = None) -> dict:
    return {
        "status": "UNAVAILABLE",
        "reason": reason,
        "price_data_as_of": price_data_as_of,
        "data_as_of": None,
        "observations": 0,
        "today_pct": None,
        "avg_5d_pct": None,
        "avg_15d_pct": None,
        "avg_20d_pct": None,
        "avg_21d_pct": None,
        "vs_own_20d": None,
        "five_vs_20d": None,
        "fifteen_vs_20d": None,
        "five_vs_prior_15d": None,
        "baseline_trend": "UNAVAILABLE",
        "short_trend": "UNAVAILABLE",
        "above_baseline_days_15": None,
        "volume": {"today": None, "avg_20d": None, "vs_own_20d": None, "label": "UNAVAILABLE"},
        "liquidity": {"today_turnover": None, "avg_turnover_20d": None},
        "sparkline": [],
    }
