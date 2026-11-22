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

from app.engines.research.stock_profile import fmt_date, resample_ohlcv
from app.domains.delivery_windows import weighted_frame_average, quantity_series, dated_delivery_frame, percentage_signal_allowed


def _phase_stats(df_slice: pd.DataFrame) -> dict:
    if len(df_slice) == 0:
        return {"avg_deliv": None, "avg_dv": None, "up_days": 0, "total": 0}
    dv = quantity_series(df_slice)
    up = (df_slice["close"] >= df_slice["open"]).sum()
    return {
        "avg_deliv": weighted_frame_average(df_slice, regular=False),
        "avg_dv": round(float(dv.mean()) / 1e5, 1) if dv.notna().all() else None,
        "up_days": int(up),
        "total": len(df_slice),
    }


def _phase_label(stats: dict, base_avg: float) -> str:
    if stats["avg_deliv"] is None or base_avg is None:
        return "—"
    if stats["avg_deliv"] >= base_avg * 1.10:
        return "Accumulation"
    if stats["avg_deliv"] <= base_avg * 0.90:
        return "Distribution/Weak"
    return "Neutral"


def detect_breakout_retracement(df: pd.DataFrame, timeframe: Literal["daily", "weekly"] = "daily") -> dict:
    is_weekly = timeframe == "weekly"

    columns = [name for name in ("DATE", "open", "close", "high", "low", "volume", "deliv_pct", "deliv_qty", "series") if name in df]
    if is_weekly:
        deliv = resample_ohlcv(df[columns].tail(252), "W-FRI")
        min_bars = 8
    else:
        deliv = dated_delivery_frame(df[columns]).tail(60)
        min_bars = 20
    # Keep holes in the dated window rather than treating missing sessions as
    # older consecutive observations. Price-only chart rows remain available.
    if deliv.empty or deliv["close"].isna().any():
        return {"status": "PENDING", "error": "Incomplete dated price window for breakout comparison.", "timeframe": timeframe}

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
    avg_deliv_base = weighted_frame_average(deliv, regular=False)
    percentage_applicable = percentage_signal_allowed(deliv, regular=False)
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
    pre_accum = bool(percentage_applicable and avg_deliv_base is not None and s10["avg_deliv"] is not None and s10["avg_deliv"] >= avg_deliv_base * 1.08)
    retr_accum = bool(percentage_applicable and avg_deliv_base is not None and sr["avg_deliv"] is not None and sr["avg_deliv"] >= avg_deliv_base * 1.05)
    retr_dist = bool(percentage_applicable and avg_deliv_base is not None and sr["avg_deliv"] is not None and sr["avg_deliv"] <= avg_deliv_base * 0.92)

    if not percentage_applicable or avg_deliv_base is None:
        verdict_label = "DELIVERY CONFIRMATION NOT APPLICABLE / PENDING"
        verdict_detail = "T2T, settlement-series changes or incomplete delivery history: review quantity, volume and price without a delivery-percentage accumulation signal."
        for phase in phases.values():
            phase["label"] = "Not applicable / Pending"
    elif pre_accum and retr_accum:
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
            "deliv_pct": round(float(row["deliv_pct"]), 2) if pd.notna(row["deliv_pct"]) else None,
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
        "avg_deliv_base": round(avg_deliv_base, 2) if avg_deliv_base is not None else None,
        "phases": phases,
        "verdict": {"label": verdict_label, "detail": verdict_detail},
        "chart_series": chart_series,
    }
