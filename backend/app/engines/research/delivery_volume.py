"""Delivery + Volume tab engine logic. Ported from the Streamlit
project's tabs/stock_profile.py sec3 block (lines 725-1526), reading
from Postgres india.prices instead of SQLite — exact thresholds/windows
kept as investigated, except OBV (now the canonical indicators/obv.py)
and delivery_pct_history's weekly/monthly buckets (dynamic, via the
existing resample_ohlcv() rather than any fixed date).
"""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd

from app.engines.indicators.obv import obv as compute_obv
from app.domains.delivery_windows import quantity_series, percentage_signal_allowed, delivery_rows
from app.domains.technical_screener.delivery import delivery_regime
from app.engines.research.breakout_retracement import detect_breakout_retracement
from app.engines.research.delivery_snapshot import build_delivery_snapshot
from app.engines.research.stock_profile import fmt_date, resample_ohlcv
from app.engines.smart_engine.analyzers import OBVDivergenceDetector


# ---------------------------------------------------------------------------
# KPI row (7 fields)
# ---------------------------------------------------------------------------

def delivery_shock(df: pd.DataFrame) -> dict:
    """Today's delivery% vs its own 20d average, as a ratio."""
    snapshot = build_delivery_snapshot(df)
    if snapshot["status"] == "UNAVAILABLE":
        return {"ratio": None, "label": "unavailable"}
    ratio = snapshot["vs_own_20d"]
    if ratio is None:
        return {"ratio": None, "label": "unavailable"}
    if ratio >= 1.8:
        label = "Shock spike"
    elif ratio >= 1.3:
        label = "Above avg"
    elif ratio <= 0.6:
        label = "Well below"
    else:
        label = "Normal"
    return {"ratio": ratio, "label": label}


def weekly_delivery_pct(df: pd.DataFrame) -> dict:
    """Current week's volume-weighted delivery% (same W-FRI resampling as
    delivery_pct_history()) vs the prior completed week."""
    weekly = resample_ohlcv(df, "W-FRI").tail(2)
    if len(weekly) == 0 or pd.isna(weekly["deliv_pct"].iloc[-1]):
        return {"deliv_pct": None, "label": "unavailable"}
    current = float(weekly["deliv_pct"].iloc[-1])
    if len(weekly) < 2:
        return {"deliv_pct": round(current, 2), "label": "This week"}
    if not percentage_signal_allowed(weekly, regular=False):
        return {"deliv_pct": round(current, 2), "label": "T2T / series change: percentage comparison not applicable"}
    if pd.isna(weekly["deliv_pct"].iloc[-2]):
        return {"deliv_pct": round(current, 2), "label": "Prior week unavailable"}
    prior = float(weekly["deliv_pct"].iloc[-2])
    if current > prior * 1.05:
        label = "Rising vs last wk"
    elif current < prior * 0.95:
        label = "Falling vs last wk"
    else:
        label = "Flat vs last wk"
    return {"deliv_pct": round(current, 2), "label": label}


def dry_up_detection(df: pd.DataFrame) -> dict:
    """Canonical dry-up read from the shared participation snapshot."""
    return build_delivery_snapshot(df)["volume"]["dry_up"]


def delivery_trend_5v15(df: pd.DataFrame) -> dict:
    """Recent 5d avg delivery% vs the prior 15d average."""
    snapshot = build_delivery_snapshot(df)
    trend = snapshot["short_trend"]
    if trend == "NOT_APPLICABLE":
        return {"trend": "NOT_APPLICABLE", "label": "T2T: use quantity / volume"}
    if trend in {"UNAVAILABLE", "INSUFFICIENT_HISTORY"}:
        return {"trend": "UNKNOWN", "label": "unavailable"}
    if trend == "RISING":
        return {"trend": "RISING", "label": "Rising"}
    if trend == "FALLING":
        return {"trend": "FALLING", "label": "Falling"}
    return {"trend": "STABLE", "label": "Stable"}


# Sustained, mostly-monotonic rise in delivery% — institutions
# accumulating in small blocks over days to avoid moving price, as
# distinct from delivery_trend_5v15's average comparison, which can
# mask or miss this specific step-wise shape. Raw day-over-day
# delivery% is too noisy for a direct tolerance check (verified against
# live data: median day-over-day dip -8.4pts, std 14.6) — a 3-day
# rolling average brings that down to a usable median dip of -3.1pts,
# std 5.3, same smoothing-before-trend-detection principle already used
# elsewhere in this codebase (OBV's MA20, Wilder RMA for RSI/ATR).
_STAIRCASE_TOLERANCE = 2.0  # points, on the 3-day rolling average
_STAIRCASE_MIN_DAYS = 5
_STAIRCASE_MAX_DAYS = 15
# Per-step tolerance alone isn't sufficient — verified against live data
# that a run can pass every step while trending net negative overall
# (several small tolerated dips compounding down). This floor requires
# genuine net upward progression over the run.
_STAIRCASE_MIN_NET_RISE = 5.0


def delivery_staircase(df: pd.DataFrame) -> dict:
    """Canonical delivery staircase from the shared participation snapshot."""
    return build_delivery_snapshot(df)["participation"]["delivery"]["staircase"]


def volume_vs_21d_avg(df: pd.DataFrame) -> dict:
    snapshot = build_delivery_snapshot(df)
    volume = snapshot["volume"]
    ratio = volume["vs_own_20d"]
    if ratio is None:
        return {"ratio": None, "label": "unavailable"}
    if volume["label"] == "SPIKE":
        label = "Spike"
    elif volume["label"] == "DRY":
        label = "Dry"
    else:
        label = "Normal"
    return {"ratio": ratio, "label": label}


def _kpi_row(df: pd.DataFrame) -> dict:
    snapshot = build_delivery_snapshot(df)
    return {
        "today_deliv": snapshot["today_pct"],
        "avg_21d_deliv": snapshot["avg_21d_pct"],
        "delivery_shock": delivery_shock(df),
        "weekly_deliv_pct": weekly_delivery_pct(df),
        "dry_up": dry_up_detection(df),
        "delivery_trend_5v15": delivery_trend_5v15(df),
        "delivery_staircase": delivery_staircase(df),
        "volume_vs_21d_avg": volume_vs_21d_avg(df),
    }


# ---------------------------------------------------------------------------
# Accumulation/Distribution — 15-day day-by-day classification table
# ---------------------------------------------------------------------------

def accumulation_distribution_days(df: pd.DataFrame) -> list[dict]:
    cls_df = df.tail(15).dropna(subset=["deliv_pct"]).copy()
    if len(cls_df) == 0:
        return []
    avg_deliv = build_delivery_snapshot(df)["avg_15d_pct"]
    cls_df["_delivery_quantity"] = quantity_series(cls_df)
    avg_vol = cls_df["volume"].mean()

    rows = []
    for _, row in cls_df.iterrows():
        price_up = row["close"] >= row["open"]
        high_deliv = avg_deliv is not None and row["deliv_pct"] >= avg_deliv
        high_vol = row["volume"] >= avg_vol * 0.8
        deliv_vol = row["_delivery_quantity"]
        vol_ratio = row["volume"] / avg_vol if avg_vol > 0 else 0

        if delivery_regime(delivery_rows(pd.DataFrame([row]))[0]) == "T2T":
            signal = "T2T mandatory delivery"
        elif avg_deliv is None or not percentage_signal_allowed(df):
            signal = "Pending"
        elif price_up and high_deliv and high_vol:
            signal = "Accumulation"
        elif not price_up and high_deliv and high_vol:
            signal = "Distribution"
        elif price_up and not high_deliv:
            signal = "Weak Up"
        elif not price_up and not high_deliv:
            signal = "Weak Down"
        else:
            signal = "Neutral"

        rows.append({
            "date": fmt_date(row["DATE"]),
            "price_change": round(float(row["close"] - row["open"]), 2),
            "deliv_pct": round(float(row["deliv_pct"]), 2),
            "vol_ratio": round(float(vol_ratio), 2),
            "deliv_vol_lakhs": round(float(deliv_vol) / 100_000, 2) if pd.notna(deliv_vol) else None,
            "signal": signal,
        })
    return list(reversed(rows))


# ---------------------------------------------------------------------------
# OBV interpretation
# ---------------------------------------------------------------------------

def obv_interpretation(df: pd.DataFrame) -> dict:
    """Reuses the existing Smart Engine OBVDivergenceDetector (swing-pivot
    divergence scan, default lookback=30) rather than a separate,
    weaker start-vs-end comparison — per the confirmed design decision."""
    result = OBVDivergenceDetector.detect(df)
    return {"divergence": result["divergence"], "description": result["description"]}


# Lookback bars for the OBV %-change badge, per timeframe. Daily uses a
# round 20-bar (~1 trading month) window; weekly/monthly reuse the same
# 12-period windows already shown elsewhere on this tab (weekly_12w /
# monthly_12m in delivery_pct_history()) rather than inventing new ones.
_OBV_CHANGE_LOOKBACK = {"daily": (20, "20d"), "weekly": (12, "12w"), "monthly": (12, "12m")}


def get_obv_summary(df: pd.DataFrame, timeframe: str) -> dict:
    """OBV divergence interpretation at daily/weekly/monthly resolution —
    same canonical obv() and OBVDivergenceDetector, just fed
    different-resolution bars via the existing resample_ohlcv() — plus
    the current OBV value and its %-change over that timeframe's
    lookback window."""
    if timeframe == "weekly":
        resampled = resample_ohlcv(df, "W-FRI")
    elif timeframe == "monthly":
        resampled = resample_ohlcv(df, "ME")
    else:
        resampled = df

    interp = obv_interpretation(resampled)
    obv_series = compute_obv(resampled)

    current_obv = float(obv_series.iloc[-1]) if len(obv_series) else None
    lookback_bars, lookback_label = _OBV_CHANGE_LOOKBACK.get(timeframe, _OBV_CHANGE_LOOKBACK["daily"])

    pct_change = None
    if current_obv is not None and len(obv_series) > lookback_bars:
        base = float(obv_series.iloc[-1 - lookback_bars])
        # A near-zero base makes %-change meaningless (can explode or
        # flip sign for no real reason) — omit rather than show a
        # fabricated number, same "—" convention used elsewhere in this
        # codebase (e.g. Sharpe when std=0).
        if abs(base) > 1e-9:
            pct_change = round((current_obv - base) / abs(base) * 100, 2)

    return {
        **interp,
        "current_obv": round(current_obv, 2) if current_obv is not None else None,
        "pct_change": pct_change,
        "lookback_label": lookback_label,
    }


# ---------------------------------------------------------------------------
# Volume Profile chart + Support/Resistance table
# ---------------------------------------------------------------------------

def volume_profile(df: pd.DataFrame, price: float) -> dict:
    vp_df = df.tail(60)
    if len(vp_df) == 0:
        return {"bins": [], "support_resistance": {"resistance": [], "current": None, "support": []}}

    vp_min = float(vp_df["low"].min())
    vp_max = float(vp_df["high"].max())
    vp_range = vp_max - vp_min
    if vp_range <= 0:
        return {"bins": [], "support_resistance": {"resistance": [], "current": None, "support": []}}

    n_buckets = 25
    buckets = np.linspace(vp_min, vp_max, n_buckets + 1)
    bucket_vol = np.zeros(n_buckets)
    bucket_dvol = np.zeros(n_buckets)

    quantities = quantity_series(vp_df)
    for index, row in vp_df.iterrows():
        low, high = float(row["low"]), float(row["high"])
        vol = float(row["volume"])
        dvol = quantities.loc[index]
        bar_range = high - low if high > low else 1
        for b in range(n_buckets):
            bl, bh = buckets[b], buckets[b + 1]
            overlap = max(0, min(high, bh) - max(low, bl))
            frac = overlap / bar_range
            bucket_vol[b] += vol * frac
            if frac > 0:
                bucket_dvol[b] += dvol * frac

    bucket_mid = [float((buckets[i] + buckets[i + 1]) / 2) for i in range(n_buckets)]
    max_vol = bucket_vol.max() if bucket_vol.max() > 0 else 1
    poc_i = int(np.argmax(bucket_vol))

    bins = []
    for i in range(n_buckets):
        is_current_zone = abs(bucket_mid[i] - price) <= 1.5 * (vp_range / n_buckets)
        bins.append({
            "price_low": round(float(buckets[i]), 2),
            "price_high": round(float(buckets[i + 1]), 2),
            "price_mid": round(float(bucket_mid[i]), 2),
            "total_volume": round(float(bucket_vol[i]), 0),
            "delivery_volume": round(float(bucket_dvol[i]), 0) if np.isfinite(bucket_dvol[i]) else None,
            "is_poc": i == poc_i,
            "is_current_zone": bool(is_current_zone),
        })

    levels = []
    for i in range(n_buckets):
        if bucket_vol[i] <= 0:
            continue
        vol = float(bucket_vol[i])
        dv = float(bucket_dvol[i])
        levels.append({
            "i": i, "price": bucket_mid[i], "vol": vol,
            "delivery_backed": (dv / vol) > 0.5 if vol > 0 else False,
            "is_poc": i == poc_i,
        })

    cur = min(levels, key=lambda x: abs(x["price"] - price)) if levels else None
    cur_i = cur["i"] if cur else -1
    resistance = sorted([x for x in levels if x["price"] > price and x["i"] != cur_i], key=lambda x: x["vol"], reverse=True)[:2]
    support = sorted([x for x in levels if x["price"] < price and x["i"] != cur_i], key=lambda x: x["vol"], reverse=True)[:2]

    def _fmt_level(lv):
        return {"price": round(lv["price"], 2), "volume": round(lv["vol"], 0),
                "is_poc": lv["is_poc"], "delivery_backed": lv["delivery_backed"]}

    return {
        "bins": bins,
        "support_resistance": {
            "resistance": [_fmt_level(x) for x in resistance],
            "current": _fmt_level(cur) if cur else None,
            "support": [_fmt_level(x) for x in support],
        },
    }


# ---------------------------------------------------------------------------
# Delivery % history — daily 60d + weekly 12w + monthly 12m + best day
# this calendar month. Weekly/monthly buckets are computed fresh from
# whatever dates are actually in `df` via resample_ohlcv() (pandas real
# calendar resampling) — no hardcoded reference date anywhere, so "this
# week"/"this month" shift automatically as new rows arrive.
# ---------------------------------------------------------------------------

def delivery_pct_history(df: pd.DataFrame) -> dict:
    daily = df.tail(60).dropna(subset=["deliv_pct"])
    daily_60d = [
        {"date": fmt_date(row["DATE"]), "deliv_pct": round(float(row["deliv_pct"]), 2), "close": round(float(row["close"]), 2)}
        for _, row in daily.iterrows()
    ]

    weekly = resample_ohlcv(df, "W-FRI").tail(12)
    weekly_12w = [
        {"week_end": fmt_date(row["DATE"]), "deliv_pct": round(float(row["deliv_pct"]), 2) if pd.notna(row.get("deliv_pct")) else None}
        for _, row in weekly.iterrows()
    ]

    monthly = resample_ohlcv(df, "ME").tail(12)
    monthly_12m = [
        {"month": fmt_date(row["DATE"]), "deliv_pct": round(float(row["deliv_pct"]), 2) if pd.notna(row.get("deliv_pct")) else None}
        for _, row in monthly.iterrows()
    ]

    # Best-day-this-month: current calendar month's single highest-
    # delivery% trading day so far.
    dates = pd.to_datetime(df["DATE"])
    now = datetime.now()
    this_month = df[(dates.dt.year == now.year) & (dates.dt.month == now.month)].dropna(subset=["deliv_pct"])
    best_day_this_month = None
    if len(this_month) > 0:
        best_row = this_month.loc[this_month["deliv_pct"].idxmax()]
        best_day_this_month = {
            "date": fmt_date(best_row["DATE"]),
            "deliv_pct": round(float(best_row["deliv_pct"]), 2),
        }

    return {
        "daily_60d": daily_60d,
        "weekly_12w": weekly_12w,
        "monthly_12m": monthly_12m,
        "best_day_this_month": best_day_this_month,
    }


# ---------------------------------------------------------------------------
# Volume Activity — last 21 days
# ---------------------------------------------------------------------------

def volume_activity_21d(df: pd.DataFrame) -> list[dict]:
    vol21 = df.tail(21)
    if len(vol21) == 0:
        return []
    avg21 = float(vol21["volume"].mean())
    out = []
    for _, row in vol21.iterrows():
        v = float(row["volume"])
        if v > avg21 * 1.5:
            classification = "spike"
        elif v < avg21 * 0.7:
            classification = "dry"
        else:
            classification = "normal"
        out.append({
            "date": fmt_date(row["DATE"]),
            "close": round(float(row["close"]), 2),
            "volume": int(v),
            "classification": classification,
        })
    return out


# ---------------------------------------------------------------------------
# Top-of-tab summary — 3-way vote (delivery / OBV / breakout-retracement),
# each a direct function call (not a second HTTP round-trip through the
# self-fetching OBV/Breakout-Retracement components) so this headline
# card never waterfalls behind its own supporting sections. Daily-only
# snapshot, decoupled from those components' own timeframe toggles.
# ---------------------------------------------------------------------------

def _delivery_vote(kpi_row: dict) -> tuple[str, str | None]:
    staircase = kpi_row["delivery_staircase"]
    if staircase["active"]:
        clause = f"delivery rising {staircase['days']} straight days"
        if staircase["read"] == "Accumulation":
            return "bullish", clause + " alongside price"
        if staircase["read"] == "Fewer traders, but conviction":
            return "bullish", clause + " (fewer traders, but conviction)"
        return "bullish", clause
    trend = kpi_row["delivery_trend_5v15"]
    if trend["trend"] == "RISING":
        return "bullish", "delivery trending up (5d vs 15d)"
    if trend["trend"] == "FALLING":
        return "bearish", "delivery trending down (5d vs 15d)"
    return "neutral", None


def _obv_vote(interpretation: dict) -> tuple[str, str | None]:
    if interpretation["divergence"] == "BULLISH":
        return "bullish", "OBV confirms"
    if interpretation["divergence"] == "BEARISH":
        return "bearish", "OBV shows hidden selling"
    return "neutral", None


_BREAKOUT_BULLISH_LABELS = {"HIGH-CONVICTION SETUP", "MODERATE SETUP"}
_BREAKOUT_BEARISH_LABELS = {"WEAK — DISTRIBUTION ON RETRACEMENT"}


def _breakout_vote(breakout: dict | None) -> tuple[str, str | None] | None:
    """None means this leg is excluded from the vote entirely (e.g. too
    little history for a verdict at all) — distinct from an available-
    but-neutral verdict like INCONCLUSIVE, which still counts."""
    if breakout is None:
        return None
    label = breakout["verdict"]["label"]
    if label in _BREAKOUT_BULLISH_LABELS:
        return "bullish", f"Breakout-Retracement shows {label}"
    if label in _BREAKOUT_BEARISH_LABELS:
        return "bearish", "Breakout-Retracement flags distribution risk on the retracement"
    return "neutral", None


def _build_headline(bullish: int, bearish: int, total: int) -> str:
    """Majority-with-no-disagreement rule, uniform across whichever
    legs are actually available (2 or 3) — any bullish vote(s) with zero
    bearish is "no disagreement", regardless of how many legs stayed
    neutral; a real split between bullish and bearish is what "mixed"
    is reserved for."""
    if total < 2:
        return "Limited data for a combined read"
    if bullish > 0 and bearish == 0:
        return "Accumulation likely"
    if bearish > 0 and bullish == 0:
        return "Distribution risk"
    if bullish > bearish:
        return "Accumulation-leaning, but mixed"
    if bearish > bullish:
        return "Distribution-leaning, but mixed"
    if bullish == 0 and bearish == 0:
        return "No strong pattern detected"
    return "Mixed signals"


def delivery_summary(df: pd.DataFrame, kpi_row: dict) -> dict:
    """One delivery headline from the shared participation engine.

    Breakout remains useful context, but it must not outvote or contradict the
    single delivery/volume/OBV observation shown by Stock Profile, Seasonality
    and GCD.  Keeping the old response keys preserves existing consumers.
    """
    snapshot = build_delivery_snapshot(df)
    participation = snapshot["participation"]
    settlement = snapshot.get("settlement") or {}
    observation = participation["observation"]
    headline_by_observation = {
        "POTENTIAL_ACCUMULATION": "Potential accumulation",
        "ACCUMULATION_CONFIRMED": "Accumulation confirmed",
        "DISTRIBUTION_WARNING": "Distribution warning",
        "RALLY_WITHOUT_PARTICIPATION": "Rally without participation",
        "SPECULATIVE_CHURN": "Speculative churn",
        "NEUTRAL": "No strong participation signal",
        "UNAVAILABLE": "Limited data for a combined read",
    }
    headline = headline_by_observation.get(observation, "No strong participation signal")
    if settlement.get("regime") == "T2T":
        headline = "T2T mandatory delivery — review quantity and volume"
    elif settlement.get("baseline_comparable") is False:
        headline = "Settlement-series change — comparable delivery baseline pending"
    breakout_raw = detect_breakout_retracement(df, "daily")
    breakout = breakout_raw if "error" not in breakout_raw else None
    structure_context = breakout["verdict"]["label"] if breakout else None
    data_state = settlement.get("note") if settlement.get("percentage_signal_applicable") is False else snapshot["reason"] or "Shared delivery, volume and pivot-OBV evidence are aligned here."
    sentence = f"{headline} — {data_state}"
    if structure_context:
        sentence += f" Structure context: {structure_context}."

    return {
        "headline": headline,
        "sentence": sentence,
        "obv_divergence": snapshot["obv"]["divergence"],
        "breakout_verdict": structure_context,
        "unanimous_bullish": participation["confidence"]["level"] == "STRONG" and observation == "ACCUMULATION_CONFIRMED",
    }


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def get_delivery_volume(symbol: str, df: pd.DataFrame) -> dict:
    price = float(df["close"].iloc[-1])
    kpi_row = _kpi_row(df)
    return {
        "symbol": symbol,
        "kpi_row": kpi_row,
        "summary": delivery_summary(df, kpi_row),
        "accumulation_distribution": accumulation_distribution_days(df),
        "volume_profile": volume_profile(df, price),
        "delivery_pct_history": delivery_pct_history(df),
        "volume_activity_21d": volume_activity_21d(df),
    }
