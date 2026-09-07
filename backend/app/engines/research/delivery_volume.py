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
from app.engines.research.breakout_retracement import detect_breakout_retracement
from app.engines.research.stock_profile import fmt_date, resample_ohlcv
from app.engines.smart_engine.analyzers import OBVDivergenceDetector


# ---------------------------------------------------------------------------
# KPI row (7 fields)
# ---------------------------------------------------------------------------

def delivery_shock(df: pd.DataFrame) -> dict:
    """Today's delivery% vs its own 20d average, as a ratio."""
    ddf = df.dropna(subset=["deliv_pct"])
    if len(ddf) == 0:
        return {"ratio": None, "label": "unavailable"}
    today = float(ddf["deliv_pct"].iloc[-1])
    avg_20d = float(ddf["deliv_pct"].tail(20).mean()) if len(ddf) >= 20 else float(ddf["deliv_pct"].mean())
    ratio = today / avg_20d if avg_20d > 0 else 0
    if ratio >= 1.8:
        label = "Shock spike"
    elif ratio >= 1.3:
        label = "Above avg"
    elif ratio <= 0.6:
        label = "Well below"
    else:
        label = "Normal"
    return {"ratio": round(ratio, 2), "label": label}


def weekly_delivery_pct(df: pd.DataFrame) -> dict:
    """Current week's volume-weighted delivery% (same W-FRI resampling as
    delivery_pct_history()) vs the prior completed week."""
    weekly = resample_ohlcv(df, "W-FRI").dropna(subset=["deliv_pct"]).tail(2)
    if len(weekly) == 0:
        return {"deliv_pct": None, "label": "unavailable"}
    current = float(weekly["deliv_pct"].iloc[-1])
    if len(weekly) < 2:
        return {"deliv_pct": round(current, 2), "label": "This week"}
    prior = float(weekly["deliv_pct"].iloc[-2])
    if current > prior * 1.05:
        label = "Rising vs last wk"
    elif current < prior * 0.95:
        label = "Falling vs last wk"
    else:
        label = "Flat vs last wk"
    return {"deliv_pct": round(current, 2), "label": label}


def dry_up_detection(df: pd.DataFrame) -> dict:
    """Consecutive most-recent days with volume < 70% of the 20d average,
    scanning back up to 30 days."""
    if len(df) < 21:
        return {"consecutive_days": 0, "is_active": False}
    avg_20d = df["volume"].tail(20).mean()
    threshold = avg_20d * 0.7
    count = 0
    for i in range(len(df) - 1, max(len(df) - 31, -1), -1):
        if df["volume"].iloc[i] < threshold:
            count += 1
        else:
            break
    return {"consecutive_days": count, "is_active": count >= 2}


def delivery_trend_5v15(df: pd.DataFrame) -> dict:
    """Recent 5d avg delivery% vs the prior 15d average."""
    ddf = df.dropna(subset=["deliv_pct"])
    if len(ddf) < 20:
        return {"trend": "UNKNOWN", "label": "unavailable"}
    rec_5 = float(ddf["deliv_pct"].tail(5).mean())
    prior_15 = float(ddf["deliv_pct"].iloc[-20:-5].mean())
    if rec_5 > prior_15 * 1.05:
        return {"trend": "RISING", "label": "Rising"}
    if rec_5 < prior_15 * 0.95:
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
    ddf = df.dropna(subset=["deliv_pct"]).reset_index(drop=True)
    inactive = {"active": False, "days": 0, "net_rise": None, "price_change_pct": None, "read": None}
    if len(ddf) < _STAIRCASE_MIN_DAYS + 3:
        return inactive

    smoothed = ddf["deliv_pct"].rolling(3).mean()
    n = len(ddf)
    count = 1
    i = n - 1
    while i > 0 and count < _STAIRCASE_MAX_DAYS:
        if pd.isna(smoothed.iloc[i]) or pd.isna(smoothed.iloc[i - 1]):
            break
        if smoothed.iloc[i] >= smoothed.iloc[i - 1] - _STAIRCASE_TOLERANCE:
            count += 1
            i -= 1
        else:
            break

    if count < _STAIRCASE_MIN_DAYS:
        return inactive

    start_idx = n - count
    net_rise = float(smoothed.iloc[n - 1] - smoothed.iloc[start_idx])
    if net_rise < _STAIRCASE_MIN_NET_RISE:
        return inactive

    price_change_pct = float((ddf["close"].iloc[n - 1] - ddf["close"].iloc[start_idx]) / ddf["close"].iloc[start_idx] * 100)

    avg_20d_vol = float(ddf["volume"].tail(20).mean())
    run_avg_vol = float(ddf["volume"].iloc[start_idx:].mean())
    volume_ratio = run_avg_vol / avg_20d_vol if avg_20d_vol > 0 else None

    if price_change_pct > 0:
        read = "Accumulation"
    elif volume_ratio is not None and volume_ratio <= 1.0:
        read = "Fewer traders, but conviction"
    else:
        read = "Delivery staircase"

    return {
        "active": True,
        "days": count,
        "net_rise": round(net_rise, 2),
        "price_change_pct": round(price_change_pct, 2),
        "read": read,
    }


def volume_vs_21d_avg(df: pd.DataFrame) -> dict:
    vol21 = df.tail(21)
    if len(vol21) < 2:
        return {"ratio": None, "label": "unavailable"}
    today_vol = float(vol21["volume"].iloc[-1])
    avg21 = float(vol21["volume"].iloc[:-1].mean()) if len(vol21) > 1 else float(vol21["volume"].mean())
    ratio = today_vol / avg21 if avg21 > 0 else 0
    if ratio >= 1.5:
        label = "Spike"
    elif ratio <= 0.7:
        label = "Dry"
    else:
        label = "Normal"
    return {"ratio": round(ratio, 2), "label": label}


def _kpi_row(df: pd.DataFrame) -> dict:
    ddf = df.dropna(subset=["deliv_pct"])
    today_deliv = float(ddf["deliv_pct"].iloc[-1]) if len(ddf) else None
    avg_21d_deliv = float(ddf["deliv_pct"].tail(21).mean()) if len(ddf) >= 2 else None
    return {
        "today_deliv": round(today_deliv, 2) if today_deliv is not None else None,
        "avg_21d_deliv": round(avg_21d_deliv, 2) if avg_21d_deliv is not None else None,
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
    avg_deliv = cls_df["deliv_pct"].mean()
    avg_vol = cls_df["volume"].mean()

    rows = []
    for _, row in cls_df.iterrows():
        price_up = row["close"] >= row["open"]
        high_deliv = row["deliv_pct"] >= avg_deliv
        high_vol = row["volume"] >= avg_vol * 0.8
        deliv_vol = row["volume"] * row["deliv_pct"] / 100
        vol_ratio = row["volume"] / avg_vol if avg_vol > 0 else 0

        if price_up and high_deliv and high_vol:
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
            "deliv_vol_lakhs": round(float(deliv_vol) / 100_000, 2),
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

    for _, row in vp_df.iterrows():
        low, high = float(row["low"]), float(row["high"])
        vol = float(row["volume"])
        deliv_pct = float(row["deliv_pct"]) if pd.notna(row.get("deliv_pct")) else 0
        dvol = vol * deliv_pct / 100
        bar_range = high - low if high > low else 1
        for b in range(n_buckets):
            bl, bh = buckets[b], buckets[b + 1]
            overlap = max(0, min(high, bh) - max(low, bl))
            frac = overlap / bar_range
            bucket_vol[b] += vol * frac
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
            "delivery_volume": round(float(bucket_dvol[i]), 0),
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
    obv = obv_interpretation(df)
    breakout_raw = detect_breakout_retracement(df, "daily")
    breakout = breakout_raw if "error" not in breakout_raw else None

    results = [_delivery_vote(kpi_row), _obv_vote(obv)]
    breakout_result = _breakout_vote(breakout)
    if breakout_result is not None:
        results.append(breakout_result)

    votes = [v for v, _ in results]
    clauses = [c for _, c in results if c]
    bullish, bearish = votes.count("bullish"), votes.count("bearish")
    headline = _build_headline(bullish, bearish, len(votes))
    sentence = f"{headline} — {', '.join(clauses)}." if clauses else f"{headline}."
    unanimous_bullish = bullish == len(votes) and bearish == 0 and len(votes) >= 2

    return {
        "headline": headline,
        "sentence": sentence,
        "obv_divergence": obv["divergence"],
        "breakout_verdict": breakout["verdict"]["label"] if breakout else None,
        "unanimous_bullish": unanimous_bullish,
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
