"""Legacy dual-timeframe EMA/OBV/ADX verdict system — a "second opinion"
alongside the Smart Engine, ported near-verbatim from the Streamlit
project's tabs/stock_profile.py::_build_verdict/_compute_adx/
_compute_obv/_combined_interp (lines 281-491). Score thresholds, factor
weights, and combiner rules are copied exactly — this must not silently
drift from the original's behavior.

The original recomputed this on every Streamlit render with zero
caching. Here it's wrapped in the same class-level TTL cache pattern
already used for live-external-call modules (fundamentals.py,
MarketRegimeDetector) — not because this does any I/O (it's pure
pandas/numpy on an already-loaded df), but so a symbol viewed
repeatedly in a short window doesn't repeat the Wilder ADX recurrence
for no reason.
"""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd

from app.engines.indicators.obv import obv as compute_obv

_CACHE: dict[str, dict] = {}
_TTL_SECONDS = 1800


def compute_adx(df: pd.DataFrame, period: int = 14) -> float | None:
    """Wilder's ADX from OHLC. Returns the latest value or None."""
    try:
        h = df["high"].values
        low = df["low"].values
        c = df["close"].values
        n = len(c)
        if n < period + 5:
            return None
        tr = np.array([max(h[i] - low[i], abs(h[i] - c[i - 1]), abs(low[i] - c[i - 1])) for i in range(1, n)])
        pdm = np.array([max(h[i] - h[i - 1], 0) if h[i] - h[i - 1] > low[i - 1] - low[i] else 0 for i in range(1, n)])
        ndm = np.array([max(low[i - 1] - low[i], 0) if low[i - 1] - low[i] > h[i] - h[i - 1] else 0 for i in range(1, n)])

        # Wilder-smoothed running SUM — correct for TR/+DM/-DM, since
        # they're only ever used as a ratio (pdi_pct/ndi_pct) where the
        # inflated scale cancels out.
        def _wilder_sum(arr: np.ndarray, p: int) -> np.ndarray:
            s = [arr[:p].sum()]
            for v in arr[p:]:
                s.append(s[-1] - s[-1] / p + v)
            return np.array(s)

        # Wilder-smoothed running AVERAGE — the original ('_wilder' reused
        # for both steps) applied the sum-based smoothing above to `dx` a
        # second time here, which inflates ADX past 100 on real data
        # (confirmed: 300+ values on real symbols, mathematically
        # impossible for a valid ADX). DX is already a bounded 0-100
        # percentage, not a magnitude to accumulate, so it needs the
        # averaging form of Wilder smoothing instead — same fix already
        # applied correctly in indicators/rsi.py's _wilder_smooth.
        def _wilder_avg(arr: np.ndarray, p: int) -> np.ndarray:
            out = [arr[:p].mean()]
            for v in arr[p:]:
                out.append((out[-1] * (p - 1) + v) / p)
            return np.array(out)

        atr = _wilder_sum(tr, period)
        pdi = _wilder_sum(pdm, period)
        ndi = _wilder_sum(ndm, period)
        pdi_pct = 100 * pdi / np.where(atr == 0, 1, atr)
        ndi_pct = 100 * ndi / np.where(atr == 0, 1, atr)
        dx = 100 * np.abs(pdi_pct - ndi_pct) / np.where(pdi_pct + ndi_pct == 0, 1, pdi_pct + ndi_pct)
        adx = _wilder_avg(dx, period)
        return round(float(adx[-1]), 1)
    except Exception:
        return None


def _adx_conf(v: float | None) -> str:
    if v is None:
        return "—"
    if v >= 40:
        return "Very strong"
    if v >= 25:
        return "Strong"
    if v >= 20:
        return "Emerging"
    return "Weak/choppy"


def build_verdict(df: pd.DataFrame, label: str = "Daily") -> dict | None:
    """Direction verdict + ADX confidence from OHLC+volume+deliv_pct.
    Requires >=22 rows, matching the original's guard."""
    try:
        if len(df) < 22:
            return None
        close = df["close"]
        last_c = float(close.iloc[-1])
        e20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
        e50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
        score = 0
        factors: dict[str, str] = {}

        # EMA50 (+/-2)
        if last_c > e50:
            score += 2
            factors["EMA50"] = "pass"
        else:
            score -= 2
            factors["EMA50"] = "fail"

        # OBV 10-bar slope (+/-2)
        obv = compute_obv(df)
        if len(obv) >= 10:
            obv_slope = float(obv.iloc[-1]) - float(obv.iloc[-10])
            if obv_slope > 0:
                score += 2
                factors["OBV"] = "pass"
            else:
                score -= 2
                factors["OBV"] = "fail"
        else:
            factors["OBV"] = "neutral"

        # Delivery % trend (+/-2)
        ddf = df.dropna(subset=["deliv_pct"]) if "deliv_pct" in df.columns else pd.DataFrame()
        if len(ddf) >= 15:
            d_rec = float(ddf["deliv_pct"].tail(5).mean())
            d_prior = float(ddf["deliv_pct"].iloc[-20:-5].mean() if len(ddf) >= 20 else ddf["deliv_pct"].iloc[:-5].mean())
            if d_rec > d_prior * 1.05:
                score += 2
                factors["Delivery"] = "pass"
            elif d_rec < d_prior * 0.95:
                score -= 2
                factors["Delivery"] = "fail"
            else:
                factors["Delivery"] = "neutral"
        else:
            factors["Delivery"] = "neutral"

        # EMA20 (+/-1)
        if last_c > e20:
            score += 1
            factors["EMA20"] = "pass"
        else:
            score -= 1
            factors["EMA20"] = "fail"

        # Volume trend (+/-1)
        if len(df) >= 20:
            v_rec = float(df["volume"].tail(5).mean())
            v_prior = float(df["volume"].iloc[-20:-5].mean())
            if v_rec > v_prior * 1.05:
                score += 1
                factors["Volume"] = "pass"
            elif v_rec < v_prior * 0.95:
                score -= 1
                factors["Volume"] = "fail"
            else:
                factors["Volume"] = "neutral"
        else:
            factors["Volume"] = "neutral"

        # RSI extreme zones (+/-1), contrarian
        delta = close.diff()
        rsi_val = None
        if len(delta) >= 15:
            gain = delta.clip(lower=0).ewm(span=14, adjust=False).mean()
            loss = (-delta).clip(lower=0).ewm(span=14, adjust=False).mean()
            rs = gain / loss.replace(0, np.nan)
            rsi_val = round(float((100 - (100 / (1 + rs))).iloc[-1]), 1)
            if rsi_val <= 22:
                score += 1
                factors["RSI"] = "pass"
            elif rsi_val >= 82:
                score -= 1
                factors["RSI"] = "fail"
            else:
                factors["RSI"] = "neutral"
        else:
            factors["RSI"] = "neutral"

        if score >= 6:
            verdict = "BULLISH"
        elif score >= 3:
            verdict = "CAUTIOUSLY BULLISH"
        elif score >= -2:
            verdict = "NEUTRAL"
        elif score >= -5:
            verdict = "CAUTIOUSLY BEARISH"
        else:
            verdict = "BEARISH"

        adx14 = compute_adx(df, 14)
        adx10 = compute_adx(df, 10)

        return {
            "label": label,
            "verdict": verdict,
            "score": score,
            "factors": factors,
            "adx14": adx14,
            "adx10": adx10,
            "adx14_conf": _adx_conf(adx14),
            "adx10_conf": _adx_conf(adx10),
            "rsi": rsi_val,
        }
    except Exception:
        return None


# Combined-state label + entry-guidance sentence, keyed by (daily bullish/
# bearish, weekly bullish/bearish) — substring match on "BULLISH"/
# "BEARISH" so CAUTIOUSLY BULLISH/BEARISH count the same as their plain
# counterparts, matching the original's behavior exactly.
def combine_verdicts(daily: dict | None, weekly: dict | None) -> dict:
    if not daily or not weekly:
        return {"label": "—", "detail": ""}

    d, w = daily["verdict"], weekly["verdict"]
    bull_d, bear_d = "BULLISH" in d, "BEARISH" in d
    bull_w, bear_w = "BULLISH" in w, "BEARISH" in w

    if bull_d and bull_w:
        return {"label": "Strong Uptrend", "detail": "Both timeframes aligned bullish. Momentum trade — ride the trend."}
    if bear_d and bull_w:
        return {
            "label": "Pullback in Uptrend",
            "detail": "Weekly uptrend intact. Daily pullback to support. Watch for daily reversal before entry.",
        }
    if bull_d and bear_w:
        return {"label": "Counter-Trend Bounce", "detail": "Weekly trend is bearish. Daily bounce may be short-lived. Avoid new longs."}
    if bear_d and bear_w:
        return {"label": "Downtrend", "detail": "Both timeframes bearish. Distribution phase — avoid longs."}
    if not bear_d and bull_w:
        return {"label": "Watch for Entry", "detail": "Weekly strong, daily consolidating. Wait for daily to confirm direction."}
    return {"label": "No Clear Edge", "detail": "Mixed signals — wait for weekly trend to commit."}


def _resample_weekly(daily_df: pd.DataFrame) -> pd.DataFrame:
    """Friday-anchored weekly OHLCV with deliv_pct as a volume-weighted
    average (not a naive mean) — matches the live UI's version, not the
    simpler Telegram-bot extraction which used .agg({"deliv_pct": "mean"})."""
    d = daily_df.copy()
    d["DATE"] = pd.to_datetime(d["DATE"])
    d = d.set_index("DATE")
    has_deliv = "deliv_pct" in d.columns
    if has_deliv:
        d["deliv_vol"] = d["volume"] * d["deliv_pct"].fillna(0) / 100
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    if has_deliv:
        agg["deliv_vol"] = "sum"
    out = d.resample("W-FRI").agg(agg).dropna(subset=["close"])
    if has_deliv:
        out["deliv_pct"] = (out["deliv_vol"] / out["volume"] * 100).clip(0, 100)
    return out.reset_index()


def get_legacy_verdict(symbol: str, df: pd.DataFrame) -> dict:
    """Daily + Weekly verdicts and their combined entry-guidance state,
    for `symbol` given its already-loaded daily price history `df`
    (DATE/open/high/low/close/volume/deliv_pct columns)."""
    cached = _CACHE.get(symbol)
    if cached and (datetime.now() - cached["time"]).total_seconds() < _TTL_SECONDS:
        return cached["data"]

    daily = build_verdict(df, "Daily")
    weekly = build_verdict(_resample_weekly(df), "Weekly")
    combined = combine_verdicts(daily, weekly)
    result = {"daily": daily, "weekly": weekly, "combined": combined}

    _CACHE[symbol] = {"data": result, "time": datetime.now()}
    return result
