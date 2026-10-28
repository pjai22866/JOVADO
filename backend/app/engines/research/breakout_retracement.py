"""Breakout-Retracement-Accumulation Detector — ported near-verbatim from
tabs/stock_profile.py lines 1065-1304 (the Delivery+Volume tab's largest
sub-section). Same auto-breakout window scan, phase stats, phase
classification thresholds, and 5-way verdict logic. Colors/HTML from the
original are dropped — this returns semantic labels only, matching how
every other feature in this build lets the frontend apply Quantora's own
token-driven color scheme rather than porting hex codes.
"""
from __future__ import annotations

from typing import Literal

import pandas as pd

from app.engines.research.stock_profile import fmt_date


def _phase_stats(df_slice: pd.DataFrame) -> dict:
    if len(df_slice) == 0:
        return {"avg_deliv": None, "avg_dv": None, "up_days": 0, "total": 0}
    dv = df_slice["volume"] * df_slice["deliv_pct"] / 100
    up = (df_slice["close"] >= df_slice["open"]).sum()
    return {
        "avg_deliv": round(float(df_slice["deliv_pct"].mean()), 1),
        "avg_dv": round(float(dv.mean()) / 1e5, 1),
        "up_days": int(up),
        "total": len(df_slice),
    }


def _phase_label(stats: dict, base_avg: float) -> str:
    if stats["avg_deliv"] is None:
        return "—"
    if stats["avg_deliv"] >= base_avg * 1.10:
        return "Accumulation"
    if stats["avg_deliv"] <= base_avg * 0.90:
        return "Distribution/Weak"
    return "Neutral"


def detect_breakout_retracement(df: pd.DataFrame, timeframe: Literal["daily", "weekly"] = "daily") -> dict:
    is_weekly = timeframe == "weekly"

    if is_weekly:
        base = df[["DATE", "open", "close", "high", "low", "volume", "deliv_pct"]].tail(252).copy()
        base = base.dropna(subset=["deliv_pct"])
        min_bars = 8
        if len(base) > 0:
            base["deliv_vol"] = base["volume"] * base["deliv_pct"] / 100
            base["DATE"] = pd.to_datetime(base["DATE"])
            base = base.set_index("DATE").sort_index()
            wk = base.resample("W-FRI").agg({
                "open": "first", "high": "max", "low": "min", "close": "last",
                "volume": "sum", "deliv_vol": "sum",
            }).dropna(subset=["close"])
            wk["deliv_pct"] = (wk["deliv_vol"] / wk["volume"] * 100).round(1)
            deliv = wk.reset_index()
        else:
            deliv = pd.DataFrame()
    else:
        rd_df = df[["DATE", "open", "close", "high", "low", "volume", "deliv_pct"]].tail(60).copy()
        deliv = rd_df.dropna(subset=["deliv_pct"]).copy()
        min_bars = 20

    if len(deliv) < min_bars:
        return {"error": f"Need at least {min_bars} {'weeks' if is_weekly else 'days'} of delivery data.", "timeframe": timeframe}

    deliv = deliv.reset_index(drop=True)
    closes = deliv["close"].values
    n = len(closes)

    # 1. Auto-detect breakout: scan fixed window sizes for the largest % gain.
    scan_windows = [2, 3, 4, 6] if is_weekly else [3, 5, 7, 10]
    best_gain, bo_start_i, bo_end_i = 0, 0, min(5, n - 1)
    for w in scan_windows:
        for i in range(n - w):
            gain = (closes[i + w] - closes[i]) / closes[i] * 100
            if gain > best_gain:
                best_gain, bo_start_i, bo_end_i = gain, i, i + w

    bo_date = deliv["DATE"].iloc[bo_start_i]
    bo_price = float(closes[bo_start_i])
    peak_price = float(closes[bo_end_i])
    cur_price = float(closes[-1])
    retr_pct = ((peak_price - cur_price) / (peak_price - bo_price) * 100) if peak_price != bo_price else 0

    # 2. Phase windows.
    avg_deliv_base = float(deliv["deliv_pct"].mean())
    pre10 = deliv.iloc[max(0, bo_start_i - 10):bo_start_i]
    pre15 = deliv.iloc[max(0, bo_start_i - 15):bo_start_i]
    pre20 = deliv.iloc[max(0, bo_start_i - 20):bo_start_i]
    breakout_phase = deliv.iloc[bo_start_i:bo_end_i + 1]
    retr_phase = deliv.iloc[bo_end_i + 1:]

    s10, s15, s20 = _phase_stats(pre10), _phase_stats(pre15), _phase_stats(pre20)
    sb, sr = _phase_stats(breakout_phase), _phase_stats(retr_phase)

    phases = {
        "pre_10d": {**s10, "label": _phase_label(s10, avg_deliv_base)},
        "pre_15d": {**s15, "label": _phase_label(s15, avg_deliv_base)},
        "pre_20d": {**s20, "label": _phase_label(s20, avg_deliv_base)},
        "breakout": {**sb, "label": _phase_label(sb, avg_deliv_base)},
        "retracement": {**sr, "label": _phase_label(sr, avg_deliv_base)},
    }

    # 3. Combined verdict — exact 5-way if/elif chain from the original.
    pre_accum = bool(s10["avg_deliv"] and s10["avg_deliv"] >= avg_deliv_base * 1.08)
    retr_accum = bool(sr["avg_deliv"] and sr["avg_deliv"] >= avg_deliv_base * 1.05)
    retr_dist = bool(sr["avg_deliv"] and sr["avg_deliv"] <= avg_deliv_base * 0.92)

    if pre_accum and retr_accum:
        verdict_label = "HIGH-CONVICTION SETUP"
        verdict_detail = "Elevated delivery participation before the breakout and during the retracement. Confirm with price structure and volume."
    elif pre_accum and not retr_dist:
        verdict_label = "MODERATE SETUP"
        verdict_detail = "Pre-accumulation confirmed but retracement delivery is neutral. Watch for next push."
    elif not pre_accum and retr_accum:
        verdict_label = "RETRACEMENT BUYING — NO PRE-ACCUM"
        verdict_detail = "Higher delivery participation during the pullback; the earlier phase did not show the same support."
    elif retr_dist:
        verdict_label = "WEAK — DISTRIBUTION ON RETRACEMENT"
        verdict_detail = "Delivery participation weakened during the retracement. Review price structure and volume for confirmation."
    else:
        verdict_label = "INCONCLUSIVE"
        verdict_detail = "Mixed signals — insufficient delivery data or no clear phase pattern."

    # 4. Phase-tagged chart series — every bar is exactly one of the 3
    # phases (same partition as the original's bar coloring: idx <
    # bo_start_i -> pre_breakout, idx <= bo_end_i -> breakout, else
    # retracement — no separate "none" category).
    chart_series = []
    for i, row in deliv.iterrows():
        if i < bo_start_i:
            phase = "pre_breakout"
        elif i <= bo_end_i:
            phase = "breakout"
        else:
            phase = "retracement"
        chart_series.append({
            "date": fmt_date(row["DATE"]),
            "open": round(float(row["open"]), 2),
            "high": round(float(row["high"]), 2),
            "low": round(float(row["low"]), 2),
            "close": round(float(row["close"]), 2),
            "deliv_pct": round(float(row["deliv_pct"]), 2),
            "phase": phase,
        })

    return {
        "timeframe": timeframe,
        "breakout": {
            "start_date": fmt_date(bo_date),
            "gain_pct": round(float(best_gain), 2),
            "start_price": round(bo_price, 2),
            "peak_price": round(peak_price, 2),
        },
        "retracement_pct": round(float(retr_pct), 2),
        "avg_deliv_base": round(avg_deliv_base, 2),
        "phases": phases,
        "verdict": {"label": verdict_label, "detail": verdict_detail},
        "chart_series": chart_series,
    }
