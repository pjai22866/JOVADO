"""One dated Delivery Snapshot shared by Research, GCD and Seasonality.

The database row in ``india.prices`` remains the source of truth.  This
module only normalises the common rolling windows and freshness information,
so product surfaces cannot quietly show conflicting delivery readings for the
same completed NSE session.
"""
from __future__ import annotations

import pandas as pd

from app.engines.indicators.obv import obv as compute_obv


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

    change_pct = None
    if len(prices) >= 2 and float(prices["close"].iloc[-2]):
        change_pct = _number((float(prices["close"].iloc[-1]) / float(prices["close"].iloc[-2]) - 1) * 100)
    obv_rows = prices.tail(21).copy()
    obv_rows["volume"] = pd.to_numeric(obv_rows["volume"], errors="coerce").fillna(0)
    obv_series = compute_obv(obv_rows[["close", "volume"]]) if len(obv_rows) >= 2 else pd.Series(dtype=float)
    price_change_20d = None
    obv_change = None
    if len(obv_rows) >= 2 and float(obv_rows["close"].iloc[0]):
        price_change_20d = _number((float(obv_rows["close"].iloc[-1]) / float(obv_rows["close"].iloc[0]) - 1) * 100)
    if len(obv_series) >= 2:
        obv_change = float(obv_series.iloc[-1] - obv_series.iloc[0])
    if obv_change is None:
        obv_trend = "UNAVAILABLE"
    elif obv_change > 0:
        obv_trend = "RISING"
    elif obv_change < 0:
        obv_trend = "FALLING"
    else:
        obv_trend = "FLAT"
    divergence = "NONE"
    if price_change_20d is not None and obv_change is not None:
        if price_change_20d <= 0 and obv_change > 0:
            divergence = "BULLISH"
        elif price_change_20d > 0 and obv_change < 0:
            divergence = "BEARISH"
    delivery_supportive = _trend(five_vs_20d, minimum_observations=len(deliveries)) == "RISING" or (today / avg_20d if avg_20d > 0 else 0) >= 1.10
    volume_supportive = (volume_ratio or 0) >= 0.80
    price_up = float(latest["close"]) >= float(latest["open"])
    reaction = "ACCUMULATION" if price_up and delivery_supportive and volume_supportive else "DISTRIBUTION" if not price_up and delivery_supportive and volume_supportive else "NEUTRAL"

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
            "day_change_pct": change_pct,
        },
        "liquidity": {
            "today_turnover": current_turnover,
            "avg_turnover_20d": avg_turnover_20d,
        },
        "obv": {
            "status": "READY" if len(obv_series) >= 2 else "UNAVAILABLE",
            "trend": obv_trend,
            "divergence": divergence,
            "price_change_20d_pct": price_change_20d,
        },
        "reaction": {
            "status": "READY" if current_volume is not None else "UNAVAILABLE",
            "label": reaction,
            "note": "Accumulation/distribution is a daily participation read, not a trade instruction.",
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
        "volume": {"today": None, "avg_20d": None, "vs_own_20d": None, "label": "UNAVAILABLE", "day_change_pct": None},
        "liquidity": {"today_turnover": None, "avg_turnover_20d": None},
        "obv": {"status": "UNAVAILABLE", "trend": "UNAVAILABLE", "divergence": "NONE", "price_change_20d_pct": None},
        "reaction": {"status": "UNAVAILABLE", "label": "NEUTRAL", "note": "Accumulation/distribution is a daily participation read, not a trade instruction."},
        "sparkline": [],
    }
