"""One dated Delivery Snapshot shared by Research, GCD and Seasonality.

The database row in ``india.prices`` remains the source of truth.  This
module only normalises the common rolling windows and freshness information,
so product surfaces cannot quietly show conflicting delivery readings for the
same completed NSE session.
"""
from __future__ import annotations

import pandas as pd
from types import SimpleNamespace
from app.domains.technical_screener.delivery import regular_delivery_dates, regular_delivery_metrics, weighted_delivery_average, delivery_regime, _deliverable_quantity

from app.engines.indicators.obv import obv as compute_obv
from app.domains.delivery_windows import rolling_delivery_baseline
from app.engines.smart_engine.analyzers import OBVDivergenceDetector


_RISING_RATIO = 1.05
_FALLING_RATIO = 0.95
_DRY_UP_RATIO = 0.70
_STAIRCASE_TOLERANCE = 2.0
_STAIRCASE_MIN_DAYS = 5
_STAIRCASE_MAX_DAYS = 15
_STAIRCASE_MIN_NET_RISE = 5.0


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


def _dry_up_signal(prices: pd.DataFrame) -> dict:
    """Recent volume contraction against each day's *prior* 20 sessions.

    The current bar is deliberately excluded from its own baseline.  It is a
    small but important detail: including it can make a high-volume day raise
    the threshold it is being judged against, or make a dry day look less dry.
    """
    volume = pd.to_numeric(prices["volume"], errors="coerce")
    if len(volume) < 21:
        return {"consecutive_days": 0, "is_active": False, "threshold_ratio": _DRY_UP_RATIO}

    count = 0
    lower_bound = max(20, len(volume) - 30)
    for index in range(len(volume) - 1, lower_bound - 1, -1):
        current = volume.iloc[index]
        baseline_window = volume.iloc[index - 20:index]
        baseline = baseline_window.mean() if baseline_window.notna().all() else float("nan")
        if pd.isna(current) or pd.isna(baseline) or baseline <= 0 or current >= baseline * _DRY_UP_RATIO:
            break
        count += 1
    return {"consecutive_days": count, "is_active": count >= 2, "threshold_ratio": _DRY_UP_RATIO}


def _delivery_staircase(prices: pd.DataFrame) -> dict:
    """Find a sustained, smoothed rise in delivery participation.

    This is a participation shape, not a trade setup.  It belongs in the
    shared snapshot because GCD, Seasonality and the Delivery tab should all
    read the same staircase rather than each implementing a near-copy.
    """
    deliveries = prices.copy().reset_index(drop=True)
    inactive = {"active": False, "days": 0, "net_rise": None, "price_change_pct": None, "read": None}
    if len(deliveries) < _STAIRCASE_MIN_DAYS + 3:
        return inactive

    smooth = rolling_delivery_baseline(deliveries, 3, exclude_latest=False)
    count = 1
    index = len(deliveries) - 1
    while index > 0 and count < _STAIRCASE_MAX_DAYS:
        if pd.isna(smooth.iloc[index]) or pd.isna(smooth.iloc[index - 1]):
            break
        if smooth.iloc[index] >= smooth.iloc[index - 1] - _STAIRCASE_TOLERANCE:
            count += 1
            index -= 1
        else:
            break

    if count < _STAIRCASE_MIN_DAYS:
        return inactive
    start = len(deliveries) - count
    net_rise = float(smooth.iloc[-1] - smooth.iloc[start])
    if net_rise < _STAIRCASE_MIN_NET_RISE:
        return inactive

    start_close = float(deliveries["close"].iloc[start])
    end_close = float(deliveries["close"].iloc[-1])
    price_change = ((end_close / start_close) - 1) * 100 if start_close else None
    run_volume = pd.to_numeric(deliveries["volume"].iloc[start:], errors="coerce").mean()
    prior_volume = pd.to_numeric(deliveries["volume"].tail(20), errors="coerce").mean()
    volume_ratio = run_volume / prior_volume if prior_volume and prior_volume > 0 else None
    if price_change is not None and price_change > 0:
        read = "Accumulation"
    elif volume_ratio is not None and volume_ratio <= 1:
        read = "Fewer traders, but conviction"
    else:
        read = "Delivery staircase"
    return {
        "active": True,
        "days": count,
        "net_rise": _number(net_rise),
        "price_change_pct": _number(price_change),
        "read": read,
    }


def _participation_confidence(
    *, status: str, observation: str, price_change: float | None,
    delivery_trend: str, volume_ratio: float | None, obv_trend: str,
    obv_divergence: str,
) -> dict:
    """Explain the strength of a research observation without a trade score."""
    if status != "READY":
        return {"level": "INSUFFICIENT", "aligned": 0, "total": 4}

    bullish = observation in {"POTENTIAL_ACCUMULATION", "ACCUMULATION_CONFIRMED"}
    bearish = observation in {"DISTRIBUTION_WARNING", "RALLY_WITHOUT_PARTICIPATION"}
    if not bullish and not bearish:
        return {"level": "WATCH", "aligned": 0, "total": 4}

    if bullish:
        inputs = (
            price_change is not None and price_change >= 0,
            delivery_trend == "RISING",
            (volume_ratio or 0) >= 0.80,
            obv_trend == "RISING" or obv_divergence == "BULLISH",
        )
    else:
        inputs = (
            price_change is not None and price_change <= 0,
            delivery_trend in {"RISING", "FALLING"},
            (volume_ratio or 0) >= 0.80,
            obv_trend == "FALLING" or obv_divergence == "BEARISH",
        )
    aligned = sum(inputs)
    level = "STRONG" if aligned == 4 and observation in {"ACCUMULATION_CONFIRMED", "DISTRIBUTION_WARNING"} else "MODERATE" if aligned >= 3 else "WATCH"
    return {"level": level, "aligned": aligned, "total": 4}


def build_delivery_snapshot(history: pd.DataFrame) -> dict:
    """Build the canonical delivery/participation view from dated price rows.

    ``history`` must contain the locally stored daily NSE fields used across
    JOVADO: DATE, close, volume and (when published) deliv_pct.  The snapshot
    intentionally exposes both historical semantics already used by the app:

    * ``baseline_trend``: weighted recent 5D versus weighted inclusive 20D (GCD).
    * ``short_trend``: weighted recent 5D versus preceding, disjoint 15D.
    * ``vs_own_20d``: latest official % versus weighted prior 20D, excluding latest.

    Keeping both named prevents a vague single "trend" from being interpreted
    differently on separate pages.
    """
    required = {"DATE", "close", "volume"}
    if history.empty or not required.issubset(history.columns):
        return _unavailable_snapshot("No imported daily price history is stored for this symbol.")

    prices = history.copy()
    prices["DATE"] = pd.to_datetime(prices["DATE"], errors="coerce")
    # SQL numeric values are normally returned as ``Decimal`` objects, while
    # imported/backfilled rows can also arrive as strings.  Pandas preserves a
    # mixed column as ``object``; NumPy cannot calculate ``sign(diff())`` on
    # that mixture, which previously made the OBV part of an otherwise valid
    # Seasonality reply fail completely.  Normalise the canonical numeric
    # fields here so every consumer (Research, GCD and Telegram) gets the same
    # safe calculation.
    prices["close"] = pd.to_numeric(prices["close"], errors="coerce")
    prices["volume"] = pd.to_numeric(prices["volume"], errors="coerce")
    prices = prices.dropna(subset=["DATE", "close"]).sort_values("DATE").reset_index(drop=True)
    if prices.empty:
        return _unavailable_snapshot("No valid dated daily price history is stored for this symbol.")

    price_as_of = _date_label(prices["DATE"].iloc[-1])
    if "deliv_pct" not in prices.columns:
        prices["deliv_pct"] = float("nan")
    prices["deliv_pct"] = pd.to_numeric(prices["deliv_pct"], errors="coerce")
    prices.loc[~prices["deliv_pct"].between(0, 100), "deliv_pct"] = float("nan")
    deliveries = prices.dropna(subset=["deliv_pct"]).copy().reset_index(drop=True)
    quantity_rows = [row for row in prices.itertuples(index=False) if _deliverable_quantity(row)[0] is not None]
    delivery_as_of = _date_label(quantity_rows[-1].DATE) if quantity_rows else None
    is_fresh = delivery_as_of == price_as_of
    # Fixed regular exchange-session slots, including holes in local coverage.
    target = pd.Timestamp(price_as_of).date()
    dates = regular_delivery_dates(target)
    by_date = {
        row.DATE.date(): SimpleNamespace(volume=row.volume, deliv_pct=row.deliv_pct,
            deliv_qty=getattr(row, "deliv_qty", None), **({"series":getattr(row,"series",None)} if "series" in history else {}))
        for row in prices.itertuples(index=False)
    }
    current = by_date.get(target)
    prior = [by_date.get(day) for day in dates]
    metrics = regular_delivery_metrics(current, prior)
    def average(days, rows):
        result = weighted_delivery_average(rows, days)
        return float(result) if result is not None else None
    inclusive = [*prior, current]
    today = float(current.deliv_pct) if current is not None and pd.notna(current.deliv_pct) else None
    avg_5d = average(5, inclusive)
    avg_15d = average(15, inclusive)
    avg_20d = average(20, inclusive)
    avg_21d = average(21, inclusive)
    prior_15d = average(15, inclusive[-20:-5])
    baseline_20d = metrics["weighted_delivery_20"]
    def ratio(value, baseline):
        return float(value / float(baseline)) if value is not None and baseline is not None and baseline > 0 else None
    five_vs_20d = ratio(avg_5d, avg_20d)
    fifteen_vs_20d = ratio(avg_15d, avg_20d)
    five_vs_prior_15d = ratio(avg_5d, prior_15d)
    percentage_applicable = metrics["delivery_regime"] != "T2T" and metrics["regime_comparable"] and not ("series" in history and metrics["delivery_regime"] == "UNKNOWN")
    if not percentage_applicable:
        five_vs_20d = fifteen_vs_20d = five_vs_prior_15d = None
    above_baseline_days_15 = int((deliveries["deliv_pct"].tail(15) >= avg_20d).sum()) if avg_20d is not None else None

    recent_prices = prices.tail(21).copy()
    latest = recent_prices.iloc[-1]
    volume_baseline = recent_prices.iloc[:-1]
    current_volume = _number(pd.to_numeric(latest["volume"], errors="coerce"), 0)
    avg_volume_20d = _number(metrics["regular_average_volume"], 0)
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
    # This 20-session direction read remains useful for showing whether OBV
    # itself is rising or falling.  The canonical divergence below is pivot
    # based, which avoids treating any arbitrary start/end pair as a pattern.
    trend_divergence = "NONE"
    if price_change_20d is not None and obv_change is not None:
        if price_change_20d <= 0 and obv_change > 0:
            trend_divergence = "BULLISH"
        elif price_change_20d > 0 and obv_change < 0:
            trend_divergence = "BEARISH"
    pivot_obv = OBVDivergenceDetector.detect(prices)
    divergence = pivot_obv["divergence"]
    signal_dates = pd.to_datetime([day for day in [*dates, target] if day >= prices["DATE"].min().date()])
    signal_prices = prices.drop_duplicates("DATE", keep="last").set_index("DATE").reindex(signal_dates).rename_axis("DATE").reset_index()
    dry_up = _dry_up_signal(signal_prices)
    staircase = _delivery_staircase(signal_prices)
    baseline_trend = _trend(five_vs_20d, minimum_observations=len(quantity_rows))
    short_trend = _trend(five_vs_prior_15d, minimum_observations=len(quantity_rows))
    if metrics["delivery_regime"] == "T2T":
        baseline_trend = short_trend = "NOT_APPLICABLE"
        staircase = {"active": False, "days": 0, "net_rise": None, "price_change_pct": None, "read": "T2T mandatory delivery; inspect quantity/volume."}
    delivery_supportive = percentage_applicable and (baseline_trend == "RISING" or (float(metrics["delivery_pct_ratio"] or 0)) >= 1.10)
    volume_supportive = (volume_ratio or 0) >= 0.80
    price_up = float(latest["close"]) >= float(latest["open"])
    reaction = "ACCUMULATION" if price_up and delivery_supportive and volume_supportive else "DISTRIBUTION" if not price_up and delivery_supportive and volume_supportive else "NEUTRAL"

    # Delivery is ownership participation, not a buy/sell direction on its
    # own. These labels therefore require the stock's own baseline plus price,
    # volume and OBV context. They are research observations, not trade calls.
    delivery_divergence = "NONE"
    if price_change_20d is not None:
        if price_change_20d <= 0 and baseline_trend == "RISING" and (obv_trend == "RISING" or divergence == "BULLISH"):
            delivery_divergence = "BULLISH"
        elif price_change_20d > 0 and baseline_trend == "FALLING" and (obv_trend == "FALLING" or divergence == "BEARISH"):
            delivery_divergence = "BEARISH"

    observation = "NEUTRAL"
    if delivery_divergence == "BULLISH":
        observation = "POTENTIAL_ACCUMULATION"
    elif delivery_divergence == "BEARISH":
        observation = "RALLY_WITHOUT_PARTICIPATION"
    elif price_change_20d is not None and price_change_20d > 0 and baseline_trend == "RISING" and volume_supportive and (obv_trend == "RISING" or divergence == "BULLISH"):
        observation = "ACCUMULATION_CONFIRMED"
    elif price_change_20d is not None and price_change_20d < 0 and baseline_trend == "RISING" and volume_supportive and (obv_trend == "FALLING" or divergence == "BEARISH"):
        observation = "DISTRIBUTION_WARNING"
    elif (volume_ratio or 0) >= 1.5 and baseline_trend == "FALLING":
        observation = "SPECULATIVE_CHURN"

    status = "READY" if is_fresh else "STALE" if delivery_as_of is not None else "UNAVAILABLE"
    confidence = _participation_confidence(
        status=status,
        observation=observation,
        price_change=price_change_20d,
        delivery_trend=baseline_trend,
        volume_ratio=volume_ratio,
        obv_trend=obv_trend,
        obv_divergence=divergence,
    )

    return {
        "status": status,
        "reason": None if is_fresh else "NSE delivery quantity/percentage is not published for the latest local price session; older observations are dated separately.",
        "price_data_as_of": price_as_of,
        "data_as_of": delivery_as_of,
        "observations": int(len(quantity_rows)),
        "today_pct": _number(today),
        "avg_5d_pct": _number(avg_5d),
        "avg_15d_pct": _number(avg_15d),
        "avg_20d_pct": _number(avg_20d),
        "avg_21d_pct": _number(avg_21d),
        "vs_own_20d": _number(metrics["delivery_pct_ratio"]) if percentage_applicable else None,
        "prior_20d_pct": _number(baseline_20d),
        "calculation_method": "VOLUME_WEIGHTED",
        "window_status": "READY" if baseline_20d is not None and five_vs_prior_15d is not None else "PENDING",
        "calculation_version": "delivery_weighted_v3_t2t",
        "settlement": {
            "series": metrics["series"], "regime": metrics["delivery_regime"],
            "data_as_of": price_as_of, "baseline_comparable": metrics["regime_comparable"],
            "percentage_signal_applicable": percentage_applicable,
            "note": "Mandatory T2T delivery is not buying strength; review quantity, volume, price and liquidity." if metrics["delivery_regime"] == "T2T" else "Settlement series changed or dated T2T coverage is incomplete." if not metrics["regime_comparable"] else "Dated NSE series; missing historical series is not inferred from delivery percentage.",
        },
        "quantity_source": metrics["session_delivery_quantity_source"],
        "prior_20d_quantity_average": _number(metrics["regular_average_quantity"]),
        "quantity_vs_prior_20d": _number(metrics["regular_quantity_ratio"]),
        "five_vs_20d": _number(five_vs_20d),
        "fifteen_vs_20d": _number(fifteen_vs_20d),
        "five_vs_prior_15d": _number(five_vs_prior_15d),
        "baseline_trend": baseline_trend,
        "short_trend": short_trend,
        "above_baseline_days_15": above_baseline_days_15,
        "volume": {
            "today": current_volume,
            "avg_20d": avg_volume_20d,
            "vs_own_20d": _number(volume_ratio),
            "label": _volume_label(volume_ratio),
            "day_change_pct": change_pct,
            "dry_up": dry_up,
        },
        "liquidity": {
            "today_turnover": current_turnover,
            "avg_turnover_20d": avg_turnover_20d,
        },
        "obv": {
            "status": "READY" if len(obv_series) >= 2 else "UNAVAILABLE",
            "trend": obv_trend,
            "divergence": divergence,
            "description": pivot_obv["description"],
            "trend_divergence": trend_divergence,
            "price_change_20d_pct": price_change_20d,
        },
        "participation": {
            "observation": observation,
            "confidence": confidence,
            "delivery": {"baseline_trend": baseline_trend, "short_trend": short_trend, "staircase": staircase},
            "volume": {"label": _volume_label(volume_ratio), "relative_to_own_20d": _number(volume_ratio), "dry_up": dry_up},
            "obv": {"trend": obv_trend, "divergence": divergence},
            "note": "A market-participation observation, not a trade instruction. Price structure and location remain separate evidence.",
        },
        "delivery_signal": {
            "divergence": delivery_divergence,
            "observation": observation,
            "note": "Delivery is compared with this stock's own 20-day baseline and requires price, volume and OBV context.",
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
        "volume": {
            "today": None, "avg_20d": None, "vs_own_20d": None, "label": "UNAVAILABLE", "day_change_pct": None,
            "dry_up": {"consecutive_days": 0, "is_active": False, "threshold_ratio": _DRY_UP_RATIO},
        },
        "liquidity": {"today_turnover": None, "avg_turnover_20d": None},
        "obv": {
            "status": "UNAVAILABLE", "trend": "UNAVAILABLE", "divergence": "NONE", "description": "No OBV observation is available.",
            "trend_divergence": "NONE", "price_change_20d_pct": None,
        },
        "participation": {
            "observation": "UNAVAILABLE",
            "confidence": {"level": "INSUFFICIENT", "aligned": 0, "total": 4},
            "delivery": {"baseline_trend": "UNAVAILABLE", "short_trend": "UNAVAILABLE", "staircase": {"active": False, "days": 0, "net_rise": None, "price_change_pct": None, "read": None}},
            "volume": {"label": "UNAVAILABLE", "relative_to_own_20d": None, "dry_up": {"consecutive_days": 0, "is_active": False, "threshold_ratio": _DRY_UP_RATIO}},
            "obv": {"trend": "UNAVAILABLE", "divergence": "NONE"},
            "note": "A market-participation observation cannot be calculated from the stored data.",
        },
        "delivery_signal": {"divergence": "NONE", "observation": "UNAVAILABLE", "note": "No delivery observation is available."},
        "reaction": {"status": "UNAVAILABLE", "label": "NEUTRAL", "note": "Accumulation/distribution is a daily participation read, not a trade instruction."},
        "sparkline": [],
    }
