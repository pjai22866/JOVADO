"""Smart Engine analyzer classes — ported from the Streamlit project's
smart_engine.py (Smart Trading Engine v2). Deliberate changes from the
original, everything else is unchanged logic:

1. RSI routes through the single-source-of-truth
   app.engines.indicators.rsi (Wilder's smoothing) instead of the
   original's `.ewm(span=14, adjust=False)` shortcut approximation.
   Two call sites: PullbackAnalyzer, RSIDivergenceDetector.
2. SectorRelativeStrength and SectorRotation query Postgres
   india.sectors / india.prices directly — fixed from the original's dead
   SQLite queries against a nonexistent 'equity' table (both analyzers
   always silently returned UNKNOWN in production; caught by a bare
   except). FOAnalyzer's OI build-up and OI-price correlation are wired to
   india.fo_oi; its PCR, max pain, IV, OI-wall, rollover, and FII/DII
   sub-signals are deferred (left at their NO_DATA/None defaults) until
   the F&O module is built and fo_data.py is ported — PCR was already
   always NO_DATA in production (it queried a `fo_pcr` table that never
   existed).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from typing import Dict, List
from datetime import datetime

from sqlalchemy import text

from app.db.base import engine
from app.domains.delivery_windows import weighted_frame_average, percentage_signal_allowed, dated_delivery_frame, quantity_series, delivery_rows, comparable_delivery_regime
from app.engines.indicators.obv import obv as _obv
from app.engines.research.fo_data import get_futures_oi_series
from app.engines.indicators.rsi import rsi as _wilder_rsi
from app.engines.smart_engine.config import CONFIG


# ═══════════════════════════════════════════════════════════════════
# MARKET REGIME DETECTOR
# ═══════════════════════════════════════════════════════════════════
class MarketRegimeDetector:
    """Check overall market (Nifty) trend as a gate."""

    _cache = {}

    @staticmethod
    def get_regime(config: Dict = None) -> Dict:
        """Get current Nifty market regime."""
        cfg = config or CONFIG
        # Cache for 30 minutes
        cache_key = "nifty_regime"
        cached = MarketRegimeDetector._cache.get(cache_key)
        if cached and (datetime.now() - cached["time"]).total_seconds() < 1800:
            return cached["data"]

        result = {"trend": "UNKNOWN", "nifty_above_ema": None, "nifty_return_20d": None}
        try:
            import yfinance as yf
            nif = yf.Ticker("^NSEI").history(period="60d")
            if len(nif) >= 21:
                ema20 = nif["Close"].ewm(span=cfg["nifty_trend_period"], adjust=False).mean()
                close = float(nif["Close"].iloc[-1])
                ema_val = float(ema20.iloc[-1])
                ret_20d = (close - float(nif["Close"].iloc[-21])) / float(nif["Close"].iloc[-21]) * 100

                result["nifty_above_ema"] = close > ema_val
                result["nifty_return_20d"] = round(ret_20d, 2)

                if close > ema_val and ret_20d > 0:
                    result["trend"] = "BULLISH"
                elif close < ema_val and ret_20d < 0:
                    result["trend"] = "BEARISH"
                else:
                    result["trend"] = "NEUTRAL"

                MarketRegimeDetector._cache[cache_key] = {"data": result, "time": datetime.now()}
        except Exception:
            pass
        return result


# ═══════════════════════════════════════════════════════════════════
# SWING STRUCTURE ANALYZER
# ═══════════════════════════════════════════════════════════════════
class SwingStructureAnalyzer:
    """Maps market structure: swing + internal pivots, HH/HL/LH/LL labels,
    BoS vs CHoCH events, current state, and freshness."""

    # ---- ATR (Wilder True Range, rolling mean) ----
    @staticmethod
    def _atr(df, period=14):
        """Returns an ATR series aligned to df rows. NaN until `period` bars exist."""
        h = df["high"].astype(float)
        l = df["low"].astype(float)
        c = df["close"].astype(float)
        prev_c = c.shift(1)
        tr = pd.concat([(h - l), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
        return tr.rolling(window=period, min_periods=period).mean()

    # ---- low-level pivot detection (ATR-adaptive threshold, %-fallback) ----
    @staticmethod
    def find_swing_points(df, window=5, min_move_pct=None, lookback=None, atr_mult=None, collapse=True):
        """Pivot detection with a volatility-adaptive minimum-move filter.

        #0 ATR pivots: a swing must clear the opposite extreme by at least
        `atr_mult × ATR` (in price terms, converted to a per-bar ratio).
        ATR adapts the threshold to each stock's own volatility, so the same
        config works across low-vol (RELIANCE) and high-vol (ADANIENT) names
        and across Weekly/Daily/1H without per-timeframe tuning.

        Fallback (Option A): when ATR is unavailable (< period+1 bars), use the
        fixed `swing_min_move_pct` so thin history never crashes or returns empty.
        """
        df = df.copy().reset_index(drop=True)
        n_full = len(df)
        lookback = lookback if lookback is not None else CONFIG.get("swing_lookback", 60)
        pct_floor = (min_move_pct if min_move_pct is not None
                     else CONFIG.get("swing_min_move_pct", 3.0)) / 100.0
        atr_mult = atr_mult if atr_mult is not None else CONFIG.get("swing_atr_mult", 1.5)
        atr_period = CONFIG.get("swing_atr_period", 14)

        # ATR computed on the FULL df (needs history), then sliced with the window.
        atr_full = SwingStructureAnalyzer._atr(df, atr_period).values

        offset = max(0, n_full - lookback)
        sub = df.iloc[offset:].reset_index(drop=True)
        highs, lows = sub["high"].values, sub["low"].values
        atr_sub = atr_full[offset:]
        n = len(sub)
        _dc = "DATE" if "DATE" in sub.columns else "date"
        swings = []

        for i in range(window, n - window):
            win_h = highs[i-window:i+window+1]
            win_l = lows[i-window:i+window+1]

            # per-bar adaptive threshold (price units). Fallback to % when ATR NaN.
            atr_i = atr_sub[i]
            if np.isnan(atr_i):
                thr_h = highs[i] * pct_floor
                thr_l = lows[i] * pct_floor
            else:
                thr_h = thr_l = atr_mult * atr_i

            if highs[i] == win_h.max():
                local_low = win_l.min()
                if (highs[i] - local_low) >= thr_h:
                    swings.append({"idx": offset + i, "type": "SH",
                                   "price": float(highs[i]), "date": sub.iloc[i][_dc]})
            if lows[i] == win_l.min():
                local_high = win_h.max()
                if (local_high - lows[i]) >= thr_l:
                    swings.append({"idx": offset + i, "type": "SL",
                                   "price": float(lows[i]), "date": sub.iloc[i][_dc]})

        if not swings:
            return pd.DataFrame(columns=["idx", "type", "price", "date"])
        sdf = pd.DataFrame(swings).sort_values("idx").reset_index(drop=True)
        if not collapse:
            return sdf
        return SwingStructureAnalyzer._collapse_consecutive(sdf)

    @staticmethod
    def _collapse_consecutive(sdf):
        """Merge runs of same-type pivots into one (keep highest SH / lowest SL).
        Produces a clean alternating SH/SL sequence for the structure walk."""
        if len(sdf) == 0:
            return sdf
        rows = sdf.to_dict("records")
        out = [rows[0]]
        for r in rows[1:]:
            if r["type"] == out[-1]["type"]:
                if r["type"] == "SH" and r["price"] >= out[-1]["price"]:
                    out[-1] = r
                elif r["type"] == "SL" and r["price"] <= out[-1]["price"]:
                    out[-1] = r
                # else keep the existing more-extreme pivot
            else:
                out.append(r)
        return pd.DataFrame(out).reset_index(drop=True)

    # ---- sequential walk: label pivots + detect BoS / CHoCH for one layer ----
    @staticmethod
    def _walk_layer(sdf, df, layer):
        """Returns (pivots, events, state) for a single structure layer.

        Phase-1 upgrades:
          #2 HISTORICAL events — every confirmed break in the sequence is logged
             as BoS (continuation) or CHoCH (reversal), not just the latest candle.
          #3 EQH/EQL — pivots within eq_tolerance_pct of the prior same-type pivot
             are tagged as Equal High / Equal Low (liquidity), not silently merged.
          #1 BETTER TREND — trend is driven by the running structural state
             (last confirmed BoS/CHoCH), so a CHoCH flips trend immediately
             instead of waiting for a count majority.
        """
        pivots, events = [], []
        if len(sdf) == 0:
            return pivots, events, {"trend": "NEUTRAL", "state": "RANGING",
                                    "eqh": [], "eql": []}

        eq_tol = CONFIG.get("eq_tolerance_pct", 0.1) / 100.0
        buffer = CONFIG.get("bos_buffer_pct", 0.15) / 100.0
        rows = sdf.to_dict("records")

        # ---- label pivots (HH/HL/LH/LL) + flag EQH/EQL vs prior same-type ----
        prev_sh = prev_sl = None
        eqh, eql = [], []
        for r in rows:
            label = None
            is_equal = False
            if r["type"] == "SH":
                if prev_sh is not None:
                    if abs(r["price"] - prev_sh) / prev_sh <= eq_tol:
                        label, is_equal = "EQH", True
                        eqh.append({"idx": r["idx"], "price": round(r["price"], 2),
                                    "date": r["date"], "layer": layer})
                    else:
                        label = "HH" if r["price"] > prev_sh else "LH"
                prev_sh = r["price"]
            else:  # SL
                if prev_sl is not None:
                    if abs(r["price"] - prev_sl) / prev_sl <= eq_tol:
                        label, is_equal = "EQL", True
                        eql.append({"idx": r["idx"], "price": round(r["price"], 2),
                                    "date": r["date"], "layer": layer})
                    else:
                        label = "HL" if r["price"] > prev_sl else "LL"
                prev_sl = r["price"]
            pivots.append({**r, "label": label, "is_equal": is_equal, "layer": layer})

        # ---- #2 + #1: walk the sequence, log historical BoS/CHoCH, track trend ----
        # `trend` updates as each break confirms; this IS the better-trend logic.
        trend = "NEUTRAL"
        ref_sh = ref_sl = None   # last confirmed swing levels to break
        for p in pivots:
            if p["type"] == "SH":
                # a swing high that exceeds the prior reference high = break up
                if ref_sh is not None and p["price"] > ref_sh * (1 + buffer):
                    if trend == "DOWNTREND":
                        ev = "CHoCH"; trend = "UPTREND"
                    else:
                        ev = "BoS"; trend = "UPTREND"
                    events.append({"idx": p["idx"], "type": ev, "direction": "BULLISH",
                                   "level": round(ref_sh, 2), "layer": layer, "date": p["date"]})
                ref_sh = p["price"] if ref_sh is None else max(ref_sh, p["price"])
            else:
                if ref_sl is not None and p["price"] < ref_sl * (1 - buffer):
                    if trend == "UPTREND":
                        ev = "CHoCH"; trend = "DOWNTREND"
                    else:
                        ev = "BoS"; trend = "DOWNTREND"
                    events.append({"idx": p["idx"], "type": ev, "direction": "BEARISH",
                                   "level": round(ref_sl, 2), "layer": layer, "date": p["date"]})
                ref_sl = p["price"] if ref_sl is None else min(ref_sl, p["price"])

        # ---- also check the LATEST CLOSE against last confirmed swing (live break) ----
        last_sh = next((p for p in reversed(pivots) if p["type"] == "SH"), None)
        last_sl = next((p for p in reversed(pivots) if p["type"] == "SL"), None)
        close = float(df["close"].iloc[-1])
        _dc = "DATE" if "DATE" in df.columns else "date"
        last_date = df.iloc[-1][_dc]
        last_idx = len(df) - 1
        if last_sh and close > last_sh["price"] * (1 + buffer):
            ev = "CHoCH" if trend == "DOWNTREND" else "BoS"; trend = "UPTREND"
            events.append({"idx": last_idx, "type": ev, "direction": "BULLISH",
                           "level": round(last_sh["price"], 2), "layer": layer,
                           "date": last_date, "live": True})
        elif last_sl and close < last_sl["price"] * (1 - buffer):
            ev = "CHoCH" if trend == "UPTREND" else "BoS"; trend = "DOWNTREND"
            events.append({"idx": last_idx, "type": ev, "direction": "BEARISH",
                           "level": round(last_sl["price"], 2), "layer": layer,
                           "date": last_date, "live": True})

        # ---- derive state from final trend + last event ----
        if trend == "NEUTRAL":
            state = "RANGING"
        else:
            last_ev = events[-1] if events else None
            if last_ev and last_ev["type"] == "CHoCH":
                state = "BULLISH_CHOCH" if trend == "UPTREND" else "BEARISH_CHOCH"
            else:
                state = f"{trend}_INTACT"

        return pivots, events, {"trend": trend, "state": state, "eqh": eqh, "eql": eql}

    # ---- freshness from the bias-relevant pivot ----
    @staticmethod
    def _freshness(pivots, df_len, trend):
        if not pivots or df_len <= 0:
            return 0
        # pick the pivot that anchors the current bias
        want = "SH" if trend == "UPTREND" else "SL" if trend == "DOWNTREND" else None
        ref = None
        if want:
            ref = next((p for p in reversed(pivots) if p["type"] == want), None)
        if ref is None:
            ref = pivots[-1]
        bars_since = df_len - int(ref["idx"])
        fd = CONFIG.get("structure_freshness_days", 15)
        if bars_since <= fd:      return 100
        if bars_since <= fd * 2:  return 60
        if bars_since <= fd * 3:  return 30
        return 10

    # ---- #4 LIQUIDITY SWEEP detection (A2 + B1 + D1) ----
    @staticmethod
    def _detect_sweeps(df, eqh, eql, layer="SWING"):
        """Detect stop-hunts of EQH/EQL liquidity.

        A sweep = price WICKS past a liquidity level then CLOSES back on the
        origin side within <=2 bars (A2). Distinguishes from BoS, which CLOSES
        beyond the level. Min pierce depth = 0.1 x ATR (D1) filters trivial touches.
        Levels = EQH/EQL only (B1).

          Bearish sweep (of EQH): high pierces above EQH, closes back below
                                  => sell-side liquidity grabbed, reversal-down bias
          Bullish sweep (of EQL): low pierces below EQL, closes back above
                                  => buy-side liquidity grabbed, reversal-up bias
        """
        sweeps = []
        if df is None or len(df) < 3:
            return sweeps

        atr = SwingStructureAnalyzer._atr(df, CONFIG.get("swing_atr_period", 14)).values
        highs = df["high"].values
        lows = df["low"].values
        closes = df["close"].values
        _dc = "DATE" if "DATE" in df.columns else "date"
        dates = df[_dc].values
        n = len(df)
        confirm_window = 2  # A2: close-back within <=2 bars

        def _pierce_depth(i):
            a = atr[i]
            if a is None or (isinstance(a, float) and np.isnan(a)):
                return None
            return 0.1 * a  # D1

        # ---- EQH (bearish sweeps) ----
        for lvl in eqh:
            level = lvl["price"]
            start = int(lvl["idx"]) + 1  # only look AFTER the EQH formed
            for i in range(max(start, 1), n):
                depth = _pierce_depth(i)
                if depth is None:
                    continue
                if highs[i] > level + depth:                 # wick pierced above
                    # look for a close back below the level within the window
                    for j in range(i, min(i + confirm_window + 1, n)):
                        if closes[j] < level:
                            sweeps.append({
                                "idx": j, "type": "SWEEP", "direction": "BEARISH",
                                "swept": "EQH", "level": round(level, 2),
                                "pierce_idx": i, "layer": layer,
                                "date": str(dates[j]),
                            })
                            break
                    break  # one sweep per level is enough

        # ---- EQL (bullish sweeps) ----
        for lvl in eql:
            level = lvl["price"]
            start = int(lvl["idx"]) + 1
            for i in range(max(start, 1), n):
                depth = _pierce_depth(i)
                if depth is None:
                    continue
                if lows[i] < level - depth:                  # wick pierced below
                    for j in range(i, min(i + confirm_window + 1, n)):
                        if closes[j] > level:
                            sweeps.append({
                                "idx": j, "type": "SWEEP", "direction": "BULLISH",
                                "swept": "EQL", "level": round(level, 2),
                                "pierce_idx": i, "layer": layer,
                                "date": str(dates[j]),
                            })
                            break
                    break

        sweeps.sort(key=lambda s: s["idx"])
        return sweeps

    # ---- MAIN: full dual-layer structure map ----
    @staticmethod
    def map_structure(df):
        if df is None or len(df) < 20:
            return SwingStructureAnalyzer._empty_map()

        # swing (major) layer
        sw = SwingStructureAnalyzer.find_swing_points(
            df, window=5,
            atr_mult=CONFIG.get("swing_atr_mult", 1.5),
            lookback=CONFIG.get("swing_lookback", 60))
        sw_piv, sw_evt, sw_state = SwingStructureAnalyzer._walk_layer(sw, df, "SWING")

        # internal (minor) layer — option A: window=2, 1.0%
        intl = SwingStructureAnalyzer.find_swing_points(
            df, window=2,
            atr_mult=CONFIG.get("internal_atr_mult", 1.0),
            lookback=CONFIG.get("swing_lookback", 60))
        in_piv, in_evt, in_state = SwingStructureAnalyzer._walk_layer(intl, df, "INTERNAL")

        trend = sw_state["trend"]
        bias = "BULLISH" if trend == "UPTREND" else "BEARISH" if trend == "DOWNTREND" else "NEUTRAL"
        last_event = sw_evt[-1] if sw_evt else None
        freshness = SwingStructureAnalyzer._freshness(sw_piv, len(df), trend)

        # #4 liquidity sweeps on EQH/EQL (both layers)
        sw_sweeps = SwingStructureAnalyzer._detect_sweeps(
            df, sw_state["eqh"], sw_state["eql"], layer="SWING")
        in_sweeps = SwingStructureAnalyzer._detect_sweeps(
            df, in_state["eqh"], in_state["eql"], layer="INTERNAL")
        last_sweep = sw_sweeps[-1] if sw_sweeps else None

        return {
            "bias": bias,
            "trend": trend,
            "structure_state": sw_state["state"],
            "last_event": last_event,
            "last_sweep": last_sweep,        # #4 most recent liquidity grab
            "freshness": freshness,
            "pivots": sw_piv,
            "events": sw_evt,
            "sweeps": sw_sweeps,             # #4 full sweep history (swing layer)
            "eqh": sw_state["eqh"],          # #3 Equal Highs (sell-side liquidity above)
            "eql": sw_state["eql"],          # #3 Equal Lows (buy-side liquidity below)
            "internal": {
                "trend": in_state["trend"],
                "state": in_state["state"],
                "pivots": in_piv,
                "events": in_evt,
                "sweeps": in_sweeps,
                "eqh": in_state["eqh"],
                "eql": in_state["eql"],
            },
        }

    @staticmethod
    def _empty_map():
        return {"bias": "NEUTRAL", "trend": "NEUTRAL", "structure_state": "INSUFFICIENT",
                "last_event": None, "last_sweep": None, "freshness": 0,
                "pivots": [], "events": [], "sweeps": [],
                "eqh": [], "eql": [],
                "internal": {"trend": "NEUTRAL", "state": "INSUFFICIENT", "pivots": [],
                             "events": [], "sweeps": [], "eqh": [], "eql": []}}

    # ═══════════════════════════════════════════════════════════════
    # BACKWARD-COMPAT WRAPPERS — keep existing scoring block working
    # ═══════════════════════════════════════════════════════════════
    @staticmethod
    def classify_structure(swing_df, df_len=0):
        """Compat shim. Maps new state → old return shape.
        NOTE: ignores swing_df arg; recomputes from the new mapper is not
        possible here (no df), so it derives labels from swing_df directly
        using the sequential walk for HH/HL/LH/LL counts."""
        if len(swing_df) < 4:
            return {"structure": "INSUFFICIENT", "confidence": 0,
                    "swing_highs": [], "swing_lows": [], "bias": "NEUTRAL",
                    "freshness": 0, "latest_sh": None, "latest_sl": None,
                    "hh": 0, "hl": 0, "lh": 0, "ll": 0}

        clean = SwingStructureAnalyzer._collapse_consecutive(
            swing_df.sort_values("idx").reset_index(drop=True))
        prev_sh = prev_sl = None
        hh = hl = lh = ll = 0
        for r in clean.to_dict("records"):
            if r["type"] == "SH":
                if prev_sh is not None:
                    if r["price"] > prev_sh: hh += 1
                    else: lh += 1
                prev_sh = r["price"]
            else:
                if prev_sl is not None:
                    if r["price"] > prev_sl: hl += 1
                    else: ll += 1
                prev_sl = r["price"]

        if hh >= 1 and hl >= 1:
            structure, bias = "HH/HL", "BULLISH"
        elif lh >= 1 and ll >= 1:
            structure, bias = "LH/LL", "BEARISH"
        elif hh >= 1 or hl >= 1:
            structure, bias = "WEAK_BULLISH", "BULLISH"
        elif lh >= 1 or ll >= 1:
            structure, bias = "WEAK_BEARISH", "BEARISH"
        else:
            structure, bias = "RANGING", "NEUTRAL"

        bull_ev, bear_ev = hh + hl, lh + ll
        total = bull_ev + bear_ev
        agreement = abs(bull_ev - bear_ev) / total if total else 0.0
        confidence = int(round(agreement * 80 + (20 if total else 0)))

        # freshness from last bias-relevant pivot
        freshness = 100
        if df_len > 0:
            want = "SH" if bias == "BULLISH" else "SL" if bias == "BEARISH" else None
            ref = None
            if want is not None:
                sub = clean[clean["type"] == want]
                if len(sub) > 0:
                    ref = sub.iloc[-1]
            if ref is None:
                ref = clean.iloc[-1]
            bars_since = df_len - int(ref["idx"])
            fd = CONFIG.get("structure_freshness_days", 15)
            freshness = (100 if bars_since <= fd else 60 if bars_since <= fd*2
                         else 30 if bars_since <= fd*3 else 10)

        sh_rows = clean[clean["type"] == "SH"]
        sl_rows = clean[clean["type"] == "SL"]
        return {
            "structure": structure, "bias": bias,
            "confidence": confidence, "freshness": freshness,
            "hh": hh, "hl": hl, "lh": lh, "ll": ll,
            "swing_highs": sh_rows[["price", "date"]].to_dict("records"),
            "swing_lows": sl_rows[["price", "date"]].to_dict("records"),
            "latest_sh": float(sh_rows.iloc[-1]["price"]) if len(sh_rows) else None,
            "latest_sl": float(sl_rows.iloc[-1]["price"]) if len(sl_rows) else None,
        }

    @staticmethod
    def detect_bos(df, swing_df):
        """Compat shim. Now CHoCH-aware: returns extra keys but keeps the
        original three so existing code (bos/direction/level) is unaffected."""
        if len(swing_df) < 2 or len(df) < 2:
            return {"bos": False, "direction": None, "level": None,
                    "event": None, "is_choch": False}
        clean = SwingStructureAnalyzer._collapse_consecutive(
            swing_df.sort_values("idx").reset_index(drop=True))
        _, events, _ = SwingStructureAnalyzer._walk_layer(clean, df, "SWING")
        if not events:
            return {"bos": False, "direction": None, "level": None,
                    "event": None, "is_choch": False}
        e = events[-1]
        return {"bos": True, "direction": e["direction"], "level": e["level"],
                "event": e["type"], "is_choch": e["type"] == "CHoCH"}


# ═══════════════════════════════════════════════════════════════════
# FIBONACCI ENGINE
# ═══════════════════════════════════════════════════════════════════
class FibonacciEngine:
    LEVELS = [0, 23.6, 38.2, 50.0, 61.8, 78.6, 100.0]

    @staticmethod
    def compute_retracement(swing_low: float, swing_high: float) -> Dict:
        if swing_high <= swing_low or swing_low <= 0:
            return {"valid": False, "levels": {}}
        diff = swing_high - swing_low
        levels = {pct: round(swing_high - (diff * pct / 100), 2) for pct in FibonacciEngine.LEVELS}
        return {"valid": True, "swing_low": round(swing_low, 2),
                "swing_high": round(swing_high, 2),
                "move_pct": round((swing_high - swing_low) / swing_low * 100, 2),
                "levels": levels}

    @staticmethod
    def get_current_zone(price: float, fib_data: Dict, df: pd.DataFrame = None) -> Dict:
        if not fib_data.get("valid"):
            return {"zone": "UNKNOWN", "nearest_level": None, "quality": "UNKNOWN",
                    "reaction_confirmed": False}

        levels = fib_data["levels"]
        cfg = CONFIG
        golden_start = levels.get(cfg["fib_golden_start"])
        golden_end = levels.get(cfg["fib_golden_end"])
        broken = levels.get(cfg["fib_broken"])

        # Fix #11: Check for bullish reaction in the zone
        reaction = False
        if df is not None and len(df) >= 2:
            last = df.iloc[-1]
            prev = df.iloc[-2]
            # Bullish candle (green) with lower wick > body = rejection
            body = abs(last["close"] - last["open"])
            lower_wick = min(last["open"], last["close"]) - last["low"]
            is_green = last["close"] > last["open"]
            if is_green and lower_wick > body * 0.5:
                reaction = True
            # Or: volume spike at this level
            if len(df) >= 20:
                vol_ratio = float(last["volume"]) / float(df["volume"].tail(20).mean())
                if vol_ratio >= 1.3 and is_green:
                    reaction = True

        nearest = _nearest_fib(price, levels)

        if golden_start and golden_end and golden_end <= price <= golden_start:
            return {"zone": "GOLDEN_ZONE",
                    "description": f"Fibonacci {cfg['fib_golden_start']}-{cfg['fib_golden_end']}% zone",
                    "nearest_level": nearest, "quality": "HIGH" if reaction else "MEDIUM",
                    "reaction_confirmed": reaction}
        elif levels.get(23.6) and price >= levels[23.6]:
            return {"zone": "SHALLOW_PULLBACK",
                    "description": "Above 23.6% — shallow pullback",
                    "nearest_level": nearest, "quality": "MEDIUM" if reaction else "LOW",
                    "reaction_confirmed": reaction}
        elif broken and price < broken:
            return {"zone": "TREND_BROKEN",
                    "description": f"Below {cfg['fib_broken']}% — trend likely broken",
                    "nearest_level": nearest, "quality": "AVOID", "reaction_confirmed": False}
        else:
            return {"zone": "DEEP_PULLBACK",
                    "description": "61.8-78.6% — deep pullback, higher risk",
                    "nearest_level": nearest, "quality": "LOW",
                    "reaction_confirmed": reaction}


def _nearest_fib(price, levels):
    nearest, min_dist = None, float("inf")
    for pct, lvl in levels.items():
        dist = abs(price - lvl)
        if dist < min_dist:
            min_dist = dist
            nearest = {"level_pct": pct, "price": lvl,
                       "distance_pct": round((price - lvl) / lvl * 100, 2)}
    return nearest


# ═══════════════════════════════════════════════════════════════════
# PULLBACK ANALYZER
# ═══════════════════════════════════════════════════════════════════
class PullbackAnalyzer:
    @staticmethod
    def analyze(df: pd.DataFrame) -> Dict:
        if len(df) < 10:
            return {"quality": "INSUFFICIENT", "score": 0, "factors": {}}
        cfg = CONFIG
        recent = df.tail(20)
        high_idx = recent["high"].idxmax()
        pullback = df.loc[high_idx:]
        if len(pullback) < 3:
            return {"quality": "TOO_SHORT", "score": 0, "factors": {}}

        score, factors = 0, {}

        # Volume
        if len(pullback) >= 3:
            v_s = pullback["volume"].iloc[:3].mean()
            v_e = pullback["volume"].iloc[-3:].mean()
            v_chg = (v_e - v_s) / v_s * 100 if v_s > 0 else 0
            if v_chg < cfg["pullback_vol_decline_pct"]:
                score += 25; factors["volume"] = ("✅ Declining", "Sellers weakening")
            elif v_chg > 20:
                score -= 20; factors["volume"] = ("❌ Increasing", "Aggressive selling")
            else:
                score += 10; factors["volume"] = ("➖ Stable", "Neutral")

        # Delivery
        if "deliv_pct" in pullback.columns:
            dd = pullback
            d_s = weighted_frame_average(dd.head(2), 2) if len(dd) >= 3 else None
            d_e = weighted_frame_average(dd.tail(2), 2) if len(dd) >= 3 else None
            if d_s is not None and d_e is not None and percentage_signal_allowed(dd):
                if d_e >= d_s * 0.95:
                    score += 25; factors["delivery"] = ("✅ Stable/Rising", "Delivery participation holding")
                else:
                    score -= 15; factors["delivery"] = ("❌ Falling", "Delivery participation weakening")

        # Candle bodies
        if len(pullback) >= 3:
            body = abs(pullback["close"] - pullback["open"]).mean()
            full = (pullback["high"] - pullback["low"]).mean()
            ratio = body / full if full > 0 else 0
            if ratio < 0.4:
                score += 25; factors["candles"] = ("✅ Small bodies", "Indecision — not aggressive selling")
            elif ratio > 0.7:
                score -= 15; factors["candles"] = ("❌ Large bodies", "Strong selling")
            else:
                score += 10; factors["candles"] = ("➖ Mixed", "Normal")

        # RSI floor — Wilder's RSI over the full history for correct warmup,
        # then sliced to the pullback window. (The original recomputed RSI
        # from scratch on just the short pullback slice via the ewm
        # shortcut, which is why it used that approximation in the first
        # place — true Wilder smoothing needs >= 15 bars of context.)
        try:
            rsi_full = _wilder_rsi(df["close"], 14)
            rsi_pullback = rsi_full.loc[pullback.index].dropna()
            if len(rsi_pullback) == 0:
                factors["rsi"] = ("➖ N/A", "")
            else:
                rsi_min = float(rsi_pullback.min())
                if rsi_min >= cfg["pullback_rsi_floor"]:
                    score += 25; factors["rsi"] = ("✅ Held floor", f"RSI min {rsi_min:.0f}")
                else:
                    score -= 15; factors["rsi"] = ("❌ Broke floor", f"RSI hit {rsi_min:.0f}")
        except Exception:
            factors["rsi"] = ("➖ N/A", "")

        score = max(0, min(100, score))
        quality = "HIGH" if score >= 65 else "MEDIUM" if score >= 40 else "LOW" if score >= 20 else "POOR"
        return {"quality": quality, "score": score, "factors": factors}


# ═══════════════════════════════════════════════════════════════════
# FVG DETECTOR
# ═══════════════════════════════════════════════════════════════════
class FairValueGapDetector:
    @staticmethod
    def detect(df: pd.DataFrame, lookback: int = 40) -> List[Dict]:
        data = df.tail(lookback + 2).reset_index(drop=True)
        fvgs = []
        for i in range(2, len(data)):
            if data["low"].iloc[i] > data["high"].iloc[i-2]:
                gap_size = (data["low"].iloc[i] - data["high"].iloc[i-2]) / data["close"].iloc[i] * 100
                fvgs.append({"type": "BULLISH_FVG",
                    "top": round(float(data["low"].iloc[i]), 2),
                    "bottom": round(float(data["high"].iloc[i-2]), 2),
                    "midpoint": round(float((data["low"].iloc[i] + data["high"].iloc[i-2]) / 2), 2),
                    "gap_pct": round(gap_size, 2),
                    "age": lookback - i,
                    "quality": "HIGH" if gap_size > 1.0 else "MEDIUM" if gap_size > 0.5 else "LOW",
                    "filled": False})
            if data["high"].iloc[i] < data["low"].iloc[i-2]:
                gap_size = (data["low"].iloc[i-2] - data["high"].iloc[i]) / data["close"].iloc[i] * 100
                fvgs.append({"type": "BEARISH_FVG",
                    "top": round(float(data["low"].iloc[i-2]), 2),
                    "bottom": round(float(data["high"].iloc[i]), 2),
                    "midpoint": round(float((data["low"].iloc[i-2] + data["high"].iloc[i]) / 2), 2),
                    "gap_pct": round(gap_size, 2),
                    "age": lookback - i,
                    "quality": "HIGH" if gap_size > 1.0 else "MEDIUM" if gap_size > 0.5 else "LOW",
                    "filled": False})

        close = float(data["close"].iloc[-1])
        for f in fvgs:
            if f["type"] == "BULLISH_FVG" and close <= f["top"]:
                f["filled"] = True
            elif f["type"] == "BEARISH_FVG" and close >= f["bottom"]:
                f["filled"] = True

        # Return unfilled, sorted by quality (HIGH first), then recency
        unfilled = [f for f in fvgs if not f["filled"]]
        unfilled.sort(key=lambda x: (0 if x["quality"] == "HIGH" else 1 if x["quality"] == "MEDIUM" else 2, x["age"]))
        return unfilled


# ═══════════════════════════════════════════════════════════════════
# LIQUIDITY SWEEP
# ═══════════════════════════════════════════════════════════════════
class LiquiditySweepDetector:
    @staticmethod
    def detect(df: pd.DataFrame, lookback: int = 20) -> List[Dict]:
        data = df.tail(lookback + 5).reset_index(drop=True)
        sweeps = []
        if len(data) < 10:
            return sweeps
        _dc = "DATE" if "DATE" in data.columns else "date"
        for i in range(5, len(data)):
            recent_low = data["low"].iloc[i-5:i].min()
            recent_high = data["high"].iloc[i-5:i].max()

            # Bullish sweep + confirmation
            if data["low"].iloc[i] < recent_low and data["close"].iloc[i] > recent_low:
                confirmed = False
                if i + 2 < len(data):
                    # Close above sweep candle's high within 2 bars
                    sweep_high = data["high"].iloc[i]
                    if (data["close"].iloc[i+1] > sweep_high or
                        (i+2 < len(data) and data["close"].iloc[i+2] > sweep_high)):
                        confirmed = True
                elif i == len(data) - 1:
                    # Latest candle — can't confirm yet, mark as unconfirmed
                    confirmed = False

                sweeps.append({"type": "BULLISH_SWEEP",
                    "description": "Swept below support then reversed",
                    "level": round(float(recent_low), 2),
                    "date": data.iloc[i][_dc],
                    "confirmed": confirmed,
                    "strength": "STRONG" if confirmed else "UNCONFIRMED"})

            # Bearish sweep + confirmation
            if data["high"].iloc[i] > recent_high and data["close"].iloc[i] < recent_high:
                confirmed = False
                if i + 2 < len(data):
                    sweep_low = data["low"].iloc[i]
                    if (data["close"].iloc[i+1] < sweep_low or
                        (i+2 < len(data) and data["close"].iloc[i+2] < sweep_low)):
                        confirmed = True

                sweeps.append({"type": "BEARISH_SWEEP",
                    "description": "Swept above resistance then reversed",
                    "level": round(float(recent_high), 2),
                    "date": data.iloc[i][_dc],
                    "confirmed": confirmed,
                    "strength": "STRONG" if confirmed else "UNCONFIRMED"})

        return sweeps


# ═══════════════════════════════════════════════════════════════════
# RELATIVE STRENGTH
# ═══════════════════════════════════════════════════════════════════
class RelativeStrengthEngine:
    # Ported change: the original made a fresh, uncached yfinance call to
    # ^NSEI on every single .compute() call — across a full-universe batch
    # (thousands of symbols) that's one yfinance round-trip per symbol just
    # for this one signal. Cached here the same way MarketRegimeDetector
    # already caches its own Nifty fetch (30 min TTL, class-level dict).
    _cache = {}

    @staticmethod
    def _get_nifty_history():
        cache_key = "nifty_60d"
        cached = RelativeStrengthEngine._cache.get(cache_key)
        if cached and (datetime.now() - cached["time"]).total_seconds() < 1800:
            return cached["data"]
        nif = None
        try:
            import yfinance as yf
            nif = yf.Ticker("^NSEI").history(period="60d")
            RelativeStrengthEngine._cache[cache_key] = {"data": nif, "time": datetime.now()}
        except Exception:
            pass
        return nif

    @staticmethod
    def compute(stock_df: pd.DataFrame, period: int = 20) -> Dict:
        if len(stock_df) < period + 1:
            return {"rs_ratio": None, "rs_grade": "UNKNOWN", "stock_return": 0,
                    "nifty_return": 0, "outperformance": 0}
        stock_ret = (float(stock_df["close"].iloc[-1]) - float(stock_df["close"].iloc[-(period+1)])) / float(stock_df["close"].iloc[-(period+1)]) * 100
        nifty_ret = 0
        nif = RelativeStrengthEngine._get_nifty_history()
        if nif is not None and len(nif) >= period + 1:
            nifty_ret = (float(nif["Close"].iloc[-1]) - float(nif["Close"].iloc[-(period+1)])) / float(nif["Close"].iloc[-(period+1)]) * 100

        cfg = CONFIG
        rs = stock_ret / nifty_ret if nifty_ret != 0 else (10 if stock_ret > 0 else -10)
        if rs >= cfg["rs_strong"]:     grade = "STRONG"
        elif rs >= cfg["rs_moderate"]: grade = "MODERATE"
        elif rs >= 0:                  grade = "WEAK"
        else:                          grade = "LAGGARD"

        return {"rs_ratio": round(rs, 2), "rs_grade": grade,
                "stock_return": round(stock_ret, 2), "nifty_return": round(nifty_ret, 2),
                "outperformance": round(stock_ret - nifty_ret, 2)}


# ═══════════════════════════════════════════════════════════════════
# RS vs SECTOR — rewired to Postgres (fixes a dead 'equity' table query
# that always silently returned UNKNOWN in production; see module docstring)
# ═══════════════════════════════════════════════════════════════════
class SectorRelativeStrength:
    """Compare stock performance vs its sector peers."""

    @staticmethod
    def compute(symbol: str, stock_df: pd.DataFrame, period: int = 20) -> Dict:
        result = {"sector": "Unknown", "sector_return": 0, "stock_return": 0,
                  "alpha": 0, "grade": "UNKNOWN"}
        try:
            with engine.connect() as con:
                sec_row = con.execute(
                    text("SELECT sector FROM india.sectors WHERE symbol=:symbol"),
                    {"symbol": symbol}).fetchone()
                if not sec_row or sec_row[0] == "Unknown":
                    return result
                sector = sec_row[0]
                result["sector"] = sector

                peers = pd.read_sql(
                    text("SELECT symbol FROM india.sectors WHERE sector=:sector"),
                    con, params={"sector": sector})
                peer_syms = peers["symbol"].tolist()
                if len(peer_syms) < 3:
                    return result

                peer_rets = []
                for p in peer_syms[:30]:  # limit to 30 peers for speed
                    pdata = pd.read_sql(
                        text("SELECT close FROM india.prices WHERE symbol=:symbol "
                             "ORDER BY date DESC LIMIT :lim"),
                        con, params={"symbol": p, "lim": period + 2})
                    if len(pdata) >= period + 1:
                        ret = (float(pdata["close"].iloc[0]) - float(pdata["close"].iloc[-1])) / float(pdata["close"].iloc[-1]) * 100
                        peer_rets.append(ret)

            if not peer_rets:
                return result

            sector_avg = sum(peer_rets) / len(peer_rets)
            stock_ret = (float(stock_df["close"].iloc[-1]) - float(stock_df["close"].iloc[-(period+1)])) / float(stock_df["close"].iloc[-(period+1)]) * 100

            alpha = stock_ret - sector_avg
            result["sector_return"] = round(sector_avg, 2)
            result["stock_return"] = round(stock_ret, 2)
            result["alpha"] = round(alpha, 2)

            if alpha >= 3.0:    result["grade"] = "LEADER"
            elif alpha >= 1.0:  result["grade"] = "OUTPERFORMER"
            elif alpha >= -1.0: result["grade"] = "INLINE"
            else:               result["grade"] = "LAGGARD"

        except Exception:
            pass
        return result


# ═══════════════════════════════════════════════════════════════════
# COMPREHENSIVE F&O ANALYZER — partial port (see module docstring)
# ═══════════════════════════════════════════════════════════════════
class FOAnalyzer:
    """F&O analysis: OI build-up and OI-price correlation, from
    india.fo_oi. PCR, max pain, IV, OI walls, rollover, and FII/DII are
    deferred until the F&O module is built and fo_data.py is ported —
    `result` carries their NO_DATA/None defaults for now."""

    @staticmethod
    def full_analysis(symbol: str) -> Dict:
        """Run available F&O analyses for a symbol."""
        result = {
            "is_fo_stock": False,
            "oi_buildup": {"signal": "NO_DATA"},
            "pcr": {"value": None, "signal": "NO_DATA"},
            "max_pain": {"level": None},
            "iv": {"value": None, "percentile": None, "signal": "NO_DATA"},
            "oi_walls": {"call_wall": None, "put_wall": None},
            "oi_price_corr": {"correlation": None, "trend": "UNKNOWN"},
            "rollover": {"pct": None, "signal": "NO_DATA"},
            "fii_dii": {"fii_net": None, "dii_net": None, "signal": "NO_DATA"},
            "fo_score": 0,
            "fo_flags": [],
        }

        # Check if stock is in F&O universe as of the LATEST date
        # specifically (not "any historical row ever") - a symbol
        # recently dropped from F&O correctly shows as not-eligible
        # instead of using stale historical rows. Matches SEC6's gate.
        try:
            con = engine.connect()
            fo_check = con.execute(
                text("SELECT COUNT(*) FROM india.fo_oi WHERE symbol=:symbol "
                     "AND date=(SELECT MAX(date) FROM india.fo_oi)"),
                {"symbol": symbol}).fetchone()
            if not fo_check or fo_check[0] == 0:
                con.close()
                return result
            result["is_fo_stock"] = True
        except Exception:
            return result

        fo_score = 0

        # ── 1. OI BUILD-UP (multi-day) ─────────────────────────
        try:
            oi_data = get_futures_oi_series(symbol, limit_dates=10)
            if len(oi_data) >= 2:
                oi_now = float(oi_data["oi"].iloc[0])
                oi_prev = float(oi_data["oi"].iloc[1])
                price_now = float(oi_data["close"].iloc[0])
                price_prev = float(oi_data["close"].iloc[1])
                oi_chg = (oi_now - oi_prev) / oi_prev * 100 if oi_prev > 0 else 0
                price_chg = (price_now - price_prev) / price_prev * 100 if price_prev > 0 else 0

                buildup = {"oi_change_pct": round(oi_chg, 2),
                           "price_change_pct": round(price_chg, 2)}

                if oi_chg > 0 and price_chg > 0:
                    buildup["signal"] = "LONG_BUILDUP"
                    buildup["interpretation"] = "New longs entering — bullish"
                    fo_score += 4
                    result["fo_flags"].append("✅ OI: Long build-up")
                elif oi_chg > 0 and price_chg < 0:
                    buildup["signal"] = "SHORT_BUILDUP"
                    buildup["interpretation"] = "New shorts entering — bearish"
                    fo_score -= 4
                    result["fo_flags"].append("🔴 OI: Short build-up")
                elif oi_chg < 0 and price_chg > 0:
                    buildup["signal"] = "SHORT_COVERING"
                    buildup["interpretation"] = "Shorts exiting — bullish but watch exhaustion"
                    fo_score += 2
                    result["fo_flags"].append("⚡ OI: Short covering")
                elif oi_chg < 0 and price_chg < 0:
                    buildup["signal"] = "LONG_UNWINDING"
                    buildup["interpretation"] = "Longs exiting — bearish"
                    fo_score -= 3
                    result["fo_flags"].append("🔴 OI: Long unwinding")
                else:
                    buildup["signal"] = "NEUTRAL"
                    buildup["interpretation"] = "No significant change"

                # Multi-day OI trend (5-day)
                if len(oi_data) >= 5:
                    oi_5d = float(oi_data["oi"].iloc[4])
                    oi_5d_chg = (oi_now - oi_5d) / oi_5d * 100 if oi_5d > 0 else 0
                    buildup["oi_5d_change_pct"] = round(oi_5d_chg, 2)
                    if oi_5d_chg > 10:
                        fo_score += 2
                        result["fo_flags"].append(f"✅ OI rising +{oi_5d_chg:.0f}% over 5 days")
                    elif oi_5d_chg < -10:
                        fo_score -= 2
                        result["fo_flags"].append(f"⚠ OI falling {oi_5d_chg:.0f}% over 5 days")

                result["oi_buildup"] = buildup
        except Exception:
            pass

        # PCR, max pain, IV, OI walls, rollover, FII/DII: deferred until the
        # F&O module is built and fo_data.py is ported (see class
        # docstring). `result` already carries their NO_DATA/None defaults.

        # ── OI-PRICE CORRELATION (multi-day trend) ───────────
        try:
            oi_hist = get_futures_oi_series(symbol, limit_dates=30)
            if len(oi_hist) >= 10:
                corr = float(oi_hist["oi"].corr(oi_hist["close"]))
                result["oi_price_corr"] = {
                    "correlation": round(corr, 2),
                    "trend": "ALIGNED" if corr > 0.5 else "DIVERGING" if corr < -0.3 else "MIXED",
                }
                if corr > 0.7:
                    fo_score += 2
                    result["fo_flags"].append(f"✅ OI-Price strongly correlated ({corr:.2f}) — trend confirmed by derivatives")
                elif corr < -0.5:
                    fo_score -= 2
                    result["fo_flags"].append(f"⚠ OI-Price diverging ({corr:.2f}) — derivatives disagree with price")
        except Exception:
            pass

        try:
            con.close()
        except Exception:
            pass

        result["fo_score"] = fo_score
        return result


# ═══════════════════════════════════════════════════════════════════
# ATR EXPANSION/CONTRACTION
# ═══════════════════════════════════════════════════════════════════
class ATRAnalyzer:
    """Detect ATR expansion (breakout quality) and contraction (squeeze)."""

    @staticmethod
    def analyze(df: pd.DataFrame, period: int = 14) -> Dict:
        if len(df) < period * 3:
            return {"atr": 0, "atr_pct": 0, "regime": "UNKNOWN", "expanding": False}

        tr = pd.DataFrame({
            "hl": df["high"] - df["low"],
            "hc": abs(df["high"] - df["close"].shift(1)),
            "lc": abs(df["low"] - df["close"].shift(1))
        }).max(axis=1)

        atr = float(tr.tail(period).mean())
        atr_prev = float(tr.iloc[-(period*2):(-period)].mean())
        close = float(df["close"].iloc[-1])
        atr_pct = round(atr / close * 100, 2)

        ratio = atr / atr_prev if atr_prev > 0 else 1

        if ratio > 1.3:
            regime = "EXPANDING"
            expanding = True
        elif ratio < 0.7:
            regime = "CONTRACTING"
            expanding = False
        else:
            regime = "NORMAL"
            expanding = False

        return {
            "atr": round(atr, 2), "atr_pct": atr_pct,
            "atr_prev": round(atr_prev, 2),
            "ratio": round(ratio, 2), "regime": regime,
            "expanding": expanding,
        }


# ═══════════════════════════════════════════════════════════════════
# WEEKLY TREND ALIGNMENT
# ═══════════════════════════════════════════════════════════════════
class WeeklyTrendAnalyzer:
    """Resample daily data to weekly and check trend alignment."""

    @staticmethod
    def analyze(df: pd.DataFrame) -> Dict:
        result = {"weekly_trend": "UNKNOWN", "monthly_trend": "UNKNOWN",
                  "aligned": False, "detail": ""}
        try:
            _dc = "DATE" if "DATE" in df.columns else "date"
            wdf = df.copy()
            wdf[_dc] = pd.to_datetime(wdf[_dc])
            wdf = wdf.set_index(_dc)

            # Weekly resample
            weekly = wdf.resample("W").agg({"open": "first", "high": "max",
                                             "low": "min", "close": "last",
                                             "volume": "sum"}).dropna()

            if len(weekly) >= 10:
                ema10w = weekly["close"].ewm(span=10, adjust=False).mean()
                w_close = float(weekly["close"].iloc[-1])
                w_ema = float(ema10w.iloc[-1])
                w_prev = float(weekly["close"].iloc[-2])

                if w_close > w_ema and w_close > w_prev:
                    result["weekly_trend"] = "BULLISH"
                elif w_close < w_ema and w_close < w_prev:
                    result["weekly_trend"] = "BEARISH"
                else:
                    result["weekly_trend"] = "NEUTRAL"

            # Monthly resample
            monthly = wdf.resample("ME").agg({"open": "first", "high": "max",
                                              "low": "min", "close": "last"}).dropna()
            if len(monthly) >= 10:
                ema10m = monthly["close"].ewm(span=10, adjust=False).mean()
                m_close = float(monthly["close"].iloc[-1])
                m_ema = float(ema10m.iloc[-1])
                result["monthly_trend"] = "BULLISH" if m_close > m_ema else "BEARISH"

            # Alignment check
            result["aligned"] = (result["weekly_trend"] == "BULLISH" and
                                  result["monthly_trend"] == "BULLISH")
            result["detail"] = f"Weekly: {result['weekly_trend']} | Monthly: {result['monthly_trend']}"

        except Exception:
            pass
        return result


# ═══════════════════════════════════════════════════════════════════
# EMA ALIGNMENT
# ═══════════════════════════════════════════════════════════════════
class EMAAlignmentChecker:
    """Check if EMA 20/50/200 are stacked (bullish or bearish)."""

    @staticmethod
    def check(df: pd.DataFrame) -> Dict:
        if len(df) < 200:
            ema200 = None
        else:
            ema200 = round(float(df["close"].ewm(span=200, adjust=False).mean().iloc[-1]), 2)

        ema20 = round(float(df["close"].ewm(span=20, adjust=False).mean().iloc[-1]), 2) if len(df) >= 20 else None
        ema50 = round(float(df["close"].ewm(span=50, adjust=False).mean().iloc[-1]), 2) if len(df) >= 50 else None
        close = round(float(df["close"].iloc[-1]), 2)

        values = {"ema20": ema20, "ema50": ema50, "ema200": ema200, "close": close}

        # Bullish stack: close > ema20 > ema50 > ema200
        if all(v is not None for v in [ema20, ema50, ema200]):
            if close > ema20 > ema50 > ema200:
                return {**values, "alignment": "BULLISH_STACK", "strength": "STRONG",
                        "description": "Perfect bullish alignment: Price > EMA20 > EMA50 > EMA200"}
            elif close < ema20 < ema50 < ema200:
                return {**values, "alignment": "BEARISH_STACK", "strength": "STRONG",
                        "description": "Perfect bearish alignment: Price < EMA20 < EMA50 < EMA200"}
            elif close > ema50:
                return {**values, "alignment": "PARTIAL_BULLISH", "strength": "MODERATE",
                        "description": "Above EMA50 but not perfectly stacked"}
            else:
                return {**values, "alignment": "PARTIAL_BEARISH", "strength": "WEAK",
                        "description": "Below EMA50 — mixed signals"}
        elif ema20 and ema50:
            if close > ema20 > ema50:
                return {**values, "alignment": "BULLISH_SHORT", "strength": "MODERATE",
                        "description": "Bullish (20/50) — insufficient data for 200"}
            else:
                return {**values, "alignment": "MIXED", "strength": "WEAK",
                        "description": "Mixed EMA alignment"}
        return {**values, "alignment": "INSUFFICIENT", "strength": "UNKNOWN",
                "description": "Not enough data"}


# ═══════════════════════════════════════════════════════════════════
# RSI DIVERGENCE
# ═══════════════════════════════════════════════════════════════════
class RSIDivergenceDetector:
    """Detect bullish/bearish divergence between price and RSI."""

    @staticmethod
    def detect(df: pd.DataFrame, lookback: int = 30) -> Dict:
        result = {"divergence": "NONE", "description": "", "rsi": None}
        if len(df) < lookback + 14:
            return result

        # Compute RSI (Wilder's — df is guaranteed long enough for warmup)
        rsi_series = _wilder_rsi(df["close"], 14)
        result["rsi"] = round(float(rsi_series.iloc[-1]), 1)

        recent = df.tail(lookback).copy()
        recent_rsi = rsi_series.tail(lookback).copy()

        # Find swing lows in price and RSI
        price_lows = []
        rsi_lows = []
        for i in range(2, len(recent) - 2):
            if (recent["low"].iloc[i] <= recent["low"].iloc[i-1] and
                recent["low"].iloc[i] <= recent["low"].iloc[i-2] and
                recent["low"].iloc[i] <= recent["low"].iloc[i+1] and
                recent["low"].iloc[i] <= recent["low"].iloc[i+2]):
                price_lows.append((i, float(recent["low"].iloc[i])))
                rsi_lows.append((i, float(recent_rsi.iloc[i])))

        # Bullish divergence: price makes lower low, RSI makes higher low
        if len(price_lows) >= 2:
            p1, p2 = price_lows[-2], price_lows[-1]
            r1, r2 = rsi_lows[-2], rsi_lows[-1]
            if p2[1] < p1[1] and r2[1] > r1[1]:
                result["divergence"] = "BULLISH"
                result["description"] = f"Price lower low but RSI higher low — hidden buying pressure"
                return result

        # Find swing highs for bearish divergence
        price_highs = []
        rsi_highs = []
        for i in range(2, len(recent) - 2):
            if (recent["high"].iloc[i] >= recent["high"].iloc[i-1] and
                recent["high"].iloc[i] >= recent["high"].iloc[i-2] and
                recent["high"].iloc[i] >= recent["high"].iloc[i+1] and
                recent["high"].iloc[i] >= recent["high"].iloc[i+2]):
                price_highs.append((i, float(recent["high"].iloc[i])))
                rsi_highs.append((i, float(recent_rsi.iloc[i])))

        if len(price_highs) >= 2:
            p1, p2 = price_highs[-2], price_highs[-1]
            r1, r2 = rsi_highs[-2], rsi_highs[-1]
            if p2[1] > p1[1] and r2[1] < r1[1]:
                result["divergence"] = "BEARISH"
                result["description"] = f"Price higher high but RSI lower high — hidden selling pressure"
                return result

        result["description"] = "No divergence detected"
        return result


class OBVDivergenceDetector:
    """Detect bullish/bearish divergence between price and OBV (RSI-div pattern)."""

    @staticmethod
    def detect(df: pd.DataFrame, lookback: int = 30) -> Dict:
        result = {"divergence": "NONE", "description": ""}
        if len(df) < lookback + 5:
            return result
        obv = _obv(df)
        recent = df.tail(lookback).copy().reset_index(drop=True)
        recent_obv = obv.tail(lookback).reset_index(drop=True)
        price_lows, obv_lows = [], []
        for i in range(2, len(recent) - 2):
            if (recent["low"].iloc[i] <= recent["low"].iloc[i-1] and
                recent["low"].iloc[i] <= recent["low"].iloc[i-2] and
                recent["low"].iloc[i] <= recent["low"].iloc[i+1] and
                recent["low"].iloc[i] <= recent["low"].iloc[i+2]):
                price_lows.append((i, float(recent["low"].iloc[i])))
                obv_lows.append((i, float(recent_obv.iloc[i])))
        if len(price_lows) >= 2:
            p1, p2 = price_lows[-2], price_lows[-1]
            o1, o2 = obv_lows[-2], obv_lows[-1]
            if p2[1] < p1[1] and o2[1] > o1[1]:
                result["divergence"] = "BULLISH"
                result["description"] = "Price lower low but OBV higher low — hidden buying"
                return result
        price_highs, obv_highs = [], []
        for i in range(2, len(recent) - 2):
            if (recent["high"].iloc[i] >= recent["high"].iloc[i-1] and
                recent["high"].iloc[i] >= recent["high"].iloc[i-2] and
                recent["high"].iloc[i] >= recent["high"].iloc[i+1] and
                recent["high"].iloc[i] >= recent["high"].iloc[i+2]):
                price_highs.append((i, float(recent["high"].iloc[i])))
                obv_highs.append((i, float(recent_obv.iloc[i])))
        if len(price_highs) >= 2:
            p1, p2 = price_highs[-2], price_highs[-1]
            o1, o2 = obv_highs[-2], obv_highs[-1]
            if p2[1] > p1[1] and o2[1] < o1[1]:
                result["divergence"] = "BEARISH"
                result["description"] = "Price higher high but OBV lower high — hidden selling"
                return result
        result["description"] = "No divergence detected"
        return result


# ═══════════════════════════════════════════════════════════════════
# VOLUME PROFILE
# ═══════════════════════════════════════════════════════════════════
class VolumeProfileAnalyzer:
    """Compute Volume Profile — identify HVN (support/resistance) and LVN (breakout zones)."""

    @staticmethod
    def compute(df: pd.DataFrame, n_bins: int = 25, lookback: int = 60) -> Dict:
        data = df.tail(lookback)
        if len(data) < 10:
            return {"hvn": [], "lvn": [], "poc": None}

        price_low = float(data["low"].min())
        price_high = float(data["high"].max())
        close = float(data["close"].iloc[-1])

        bins = np.linspace(price_low, price_high, n_bins + 1)
        vol_profile = []

        _bvol = np.zeros(len(bins) - 1)
        _h = data["high"].values
        _l = data["low"].values
        _v = data["volume"].values
        for _j in range(len(_h)):
            _lo = _l[_j]; _hi = _h[_j]; _vv = float(_v[_j]) if _v[_j] == _v[_j] else 0.0
            _span = (_hi - _lo) if _hi > _lo else 1e-9
            for i in range(len(bins) - 1):
                _ov = min(_hi, bins[i+1]) - max(_lo, bins[i])
                if _ov > 0:
                    _bvol[i] += _vv * (_ov / _span)
        for i in range(len(bins) - 1):
            mid = round((bins[i] + bins[i+1]) / 2, 2)
            vol_profile.append({"price_low": round(bins[i], 2), "price_high": round(bins[i+1], 2),
                                "midpoint": mid, "volume": float(_bvol[i])})

        if not vol_profile:
            return {"hvn": [], "lvn": [], "poc": None}

        # Sort by volume
        sorted_vp = sorted(vol_profile, key=lambda x: x["volume"], reverse=True)
        avg_vol = sum(v["volume"] for v in vol_profile) / len(vol_profile)

        # HVN: High Volume Nodes (top 3 — strong S/R)
        hvn = [{"price": v["midpoint"], "volume": v["volume"],
                "type": "SUPPORT" if v["midpoint"] < close else "RESISTANCE"}
               for v in sorted_vp[:3] if v["volume"] > avg_vol]

        # LVN: Low Volume Nodes (bottom 3 — breakout zones)
        lvn = [{"price": v["midpoint"], "volume": v["volume"]}
               for v in sorted_vp[-3:] if v["volume"] < avg_vol * 0.5]

        # POC: Point of Control (highest volume level)
        poc = round(sorted_vp[0]["midpoint"], 2) if sorted_vp else None

        return {"hvn": hvn, "lvn": lvn, "poc": poc,
                "close_near_hvn": any(abs(close - h["price"]) / close * 100 < 2 for h in hvn)}


# ═══════════════════════════════════════════════════════════════════
# INSTITUTIONAL ACCUMULATION SCORE
# ═══════════════════════════════════════════════════════════════════
class InstitutionalScore:
    """Multi-window delivery + OBV trend = institutional activity score."""

    @staticmethod
    def compute(df: pd.DataFrame) -> Dict:
        result = {"score": 0, "grade": "UNKNOWN", "obv_trend": "UNKNOWN",
                  "delivery_trend": "UNKNOWN", "factors": []}
        if len(df) < 20 or "deliv_pct" not in df.columns:
            return result

        score = 0
        ddf = dated_delivery_frame(df)
        comparable = comparable_delivery_regime(delivery_rows(ddf.tail(20)))

        # OBV trend (20-day)
        obv = _obv(df)
        if len(obv) >= 20:
            obv_now = float(obv.iloc[-1])
            obv_10d = float(obv.iloc[-10])
            obv_20d = float(obv.iloc[-20])
            if obv_now > obv_10d > obv_20d:
                score += 30
                result["obv_trend"] = "RISING"
                result["factors"].append("✅ OBV consistently rising (20d)")
            elif obv_now < obv_10d < obv_20d:
                score -= 20
                result["obv_trend"] = "FALLING"
                result["factors"].append("🔴 OBV consistently falling")
            else:
                result["obv_trend"] = "MIXED"
                result["factors"].append("➖ OBV mixed")

        # Delivery volume trend
        if len(ddf) >= 20 and comparable and quantity_series(ddf.tail(20)).notna().all():
            ddf_c = ddf.copy()
            ddf_c["dv"] = quantity_series(ddf_c)
            dv_5 = float(ddf_c["dv"].tail(5).mean())
            dv_20 = float(ddf_c["dv"].tail(20).mean())
            if dv_5 > dv_20 * 1.15:
                score += 25
                result["delivery_trend"] = "RISING"
                result["factors"].append(f"✅ Delivery volume rising (5d vs 20d: +{(dv_5/dv_20-1)*100:.0f}%)")
            elif dv_5 < dv_20 * 0.85:
                score -= 15
                result["delivery_trend"] = "FALLING"
                result["factors"].append("🔴 Delivery volume falling")
            else:
                result["delivery_trend"] = "STABLE"
                result["factors"].append("➖ Delivery volume stable")

        # High delivery days (count)
        if len(ddf) >= 10 and ddf["deliv_pct"].tail(10).notna().all() and percentage_signal_allowed(ddf):
            high_d = (ddf["deliv_pct"].tail(10) >= 50).sum()
            if high_d >= 5:
                score += 20
                result["factors"].append(f"✅ {high_d}/10 high-delivery days (≥50%)")
            elif high_d <= 2:
                score -= 10
                result["factors"].append(f"⚠ Only {high_d}/10 high-delivery days")

        # Large volume spikes with delivery (block deals)
        if len(ddf) >= 20 and ddf["deliv_pct"].tail(20).notna().all() and percentage_signal_allowed(ddf):
            vol_avg = ddf["volume"].tail(20).mean()
            big_days = ((ddf["volume"].tail(10) > vol_avg * 2) & (ddf["deliv_pct"].tail(10) > 50)).sum()
            if big_days >= 2:
                score += 25
                result["factors"].append(f"⚡ {big_days} block-deal-like days (2x vol + 50%+ delivery)")

        score = max(0, min(100, score))
        if score >= 70:   result["grade"] = "STRONG_ACCUMULATION"
        elif score >= 45: result["grade"] = "MODERATE_ACCUMULATION"
        elif score >= 25: result["grade"] = "WEAK"
        else:             result["grade"] = "NO_ACCUMULATION"

        result["score"] = score
        return result


# ═══════════════════════════════════════════════════════════════════
# TREND EFFICIENCY RATIO
# ═══════════════════════════════════════════════════════════════════
class TrendEfficiency:
    """Net price movement / total price movement. Smooth trends → high efficiency."""

    @staticmethod
    def compute(df: pd.DataFrame, period: int = 20) -> Dict:
        if len(df) < period + 1:
            return {"efficiency": 0, "grade": "UNKNOWN", "description": ""}

        closes = df["close"].tail(period + 1).values
        net_move = abs(closes[-1] - closes[0])
        total_move = sum(abs(closes[i+1] - closes[i]) for i in range(len(closes)-1))
        eff = round(net_move / total_move, 3) if total_move > 0 else 0

        # 1.0 = perfectly straight line, 0 = choppy/no net movement
        if eff >= 0.6:
            grade, desc = "HIGH", "Clean directional move — high conviction trend"
        elif eff >= 0.35:
            grade, desc = "MODERATE", "Trending with some noise"
        elif eff >= 0.15:
            grade, desc = "LOW", "Choppy — trend exists but unreliable"
        else:
            grade, desc = "VERY_LOW", "Range-bound / no directional bias"

        direction = "UP" if closes[-1] > closes[0] else "DOWN"
        return {"efficiency": eff, "grade": grade, "direction": direction,
                "description": desc, "period": period}


# ═══════════════════════════════════════════════════════════════════
# ANCHORED VWAP
# ═══════════════════════════════════════════════════════════════════
class AnchoredVWAP:
    """VWAP anchored from a significant swing point — institutional reference price."""

    @staticmethod
    def compute(df: pd.DataFrame, anchor_idx: int = None) -> Dict:
        if len(df) < 20:
            return {"vwap": None, "price_vs_vwap": None, "description": ""}

        # Auto-anchor from the most recent swing low
        if anchor_idx is None:
            lows = df["low"].values
            # Find lowest low in last 40 bars
            lookback = min(40, len(df) - 1)
            recent = df.tail(lookback)
            anchor_idx = recent["low"].idxmin()

        anchored = df.loc[anchor_idx:].copy()
        if len(anchored) < 2:
            return {"vwap": None, "price_vs_vwap": None, "description": ""}

        # VWAP = cumulative(typical_price * volume) / cumulative(volume)
        tp = (anchored["high"] + anchored["low"] + anchored["close"]) / 3
        cum_tpv = (tp * anchored["volume"]).cumsum()
        cum_vol = anchored["volume"].cumsum()
        vwap = cum_tpv / cum_vol.replace(0, np.nan)

        vwap_now = round(float(vwap.iloc[-1]), 2)
        close = round(float(df["close"].iloc[-1]), 2)
        diff_pct = round((close - vwap_now) / vwap_now * 100, 2)

        if diff_pct > 2:
            desc = f"Price ₹{close} is {diff_pct}% ABOVE anchored VWAP ₹{vwap_now} — extended"
        elif diff_pct < -2:
            desc = f"Price ₹{close} is {abs(diff_pct)}% BELOW anchored VWAP ₹{vwap_now} — undervalued"
        else:
            desc = f"Price ₹{close} near anchored VWAP ₹{vwap_now} — fair value zone"

        return {"vwap": vwap_now, "close": close, "diff_pct": diff_pct,
                "above_vwap": close > vwap_now, "description": desc,
                "anchor_bars_ago": len(anchored)}


# ═══════════════════════════════════════════════════════════════════
# BOLLINGER BAND COMPRESSION
# ═══════════════════════════════════════════════════════════════════
class BBCompression:
    """Detect Bollinger Band squeeze — bands tightening before breakout."""

    @staticmethod
    def detect(df: pd.DataFrame, period: int = 20, std_mult: float = 2.0) -> Dict:
        if len(df) < period * 2:
            return {"squeeze": False, "bandwidth": 0, "regime": "UNKNOWN"}

        sma = df["close"].rolling(period).mean()
        std = df["close"].rolling(period).std()
        upper = sma + std_mult * std
        lower = sma - std_mult * std
        bandwidth = ((upper - lower) / sma * 100).dropna()

        if len(bandwidth) < 20:
            return {"squeeze": False, "bandwidth": 0, "regime": "UNKNOWN"}

        bw_now = round(float(bandwidth.iloc[-1]), 2)
        bw_avg = round(float(bandwidth.tail(60).mean()), 2) if len(bandwidth) >= 60 else round(float(bandwidth.mean()), 2)
        bw_min = round(float(bandwidth.tail(60).min()), 2)

        # Squeeze: current bandwidth is within 20% of the 60-day minimum
        at_min = bw_now <= bw_min * 1.2
        squeeze = bw_now < bw_avg * 0.6

        if squeeze or at_min:
            regime = "SQUEEZE"
            desc = f"BB Squeeze — bandwidth {bw_now}% (avg {bw_avg}%) — breakout imminent"
        elif bw_now > bw_avg * 1.4:
            regime = "EXPANSION"
            desc = f"BB Expansion — bandwidth {bw_now}% (avg {bw_avg}%) — move in progress"
        else:
            regime = "NORMAL"
            desc = f"Normal bandwidth {bw_now}% (avg {bw_avg}%)"

        return {"squeeze": squeeze or at_min, "bandwidth": bw_now,
                "avg_bandwidth": bw_avg, "min_bandwidth": bw_min,
                "regime": regime, "description": desc}


# ═══════════════════════════════════════════════════════════════════
# SECTOR ROTATION — rewired to Postgres (fixes a dead 'equity' table
# query that always silently returned UNKNOWN in production)
# ═══════════════════════════════════════════════════════════════════
class SectorRotation:
    """Check if the stock's sector is in a rotation phase (improving/deteriorating)."""

    @staticmethod
    def check(symbol: str) -> Dict:
        result = {"sector": "Unknown", "momentum": "UNKNOWN",
                  "sector_5d": 0, "sector_20d": 0, "rotation": "UNKNOWN"}
        try:
            with engine.connect() as con:
                sec_row = con.execute(
                    text("SELECT sector FROM india.sectors WHERE symbol=:symbol"),
                    {"symbol": symbol}).fetchone()
                if not sec_row or sec_row[0] == "Unknown":
                    return result
                sector = sec_row[0]
                result["sector"] = sector

                peers = pd.read_sql(
                    text("SELECT symbol FROM india.sectors WHERE sector=:sector"),
                    con, params={"sector": sector})["symbol"].tolist()

                # Compute 5d and 20d avg returns for the sector
                rets_5d, rets_20d = [], []
                for p in peers[:25]:
                    pdata = pd.read_sql(
                        text("SELECT close FROM india.prices WHERE symbol=:symbol "
                             "ORDER BY date DESC LIMIT 22"),
                        con, params={"symbol": p})
                    if len(pdata) >= 21:
                        rets_20d.append((float(pdata["close"].iloc[0]) - float(pdata["close"].iloc[-1])) / float(pdata["close"].iloc[-1]) * 100)
                    if len(pdata) >= 6:
                        rets_5d.append((float(pdata["close"].iloc[0]) - float(pdata["close"].iloc[5])) / float(pdata["close"].iloc[5]) * 100)

            if rets_5d and rets_20d:
                avg_5d = sum(rets_5d) / len(rets_5d)
                avg_20d = sum(rets_20d) / len(rets_20d)
                result["sector_5d"] = round(avg_5d, 2)
                result["sector_20d"] = round(avg_20d, 2)

                if avg_5d > 0 and avg_5d > avg_20d:
                    result["momentum"] = "IMPROVING"
                    result["rotation"] = "ROTATING_IN"
                elif avg_5d > 0 and avg_20d > 0:
                    result["momentum"] = "STRONG"
                    result["rotation"] = "ESTABLISHED"
                elif avg_5d < 0 and avg_20d > 0:
                    result["momentum"] = "DETERIORATING"
                    result["rotation"] = "ROTATING_OUT"
                elif avg_5d < 0 and avg_20d < 0:
                    result["momentum"] = "WEAK"
                    result["rotation"] = "AVOID"
                else:
                    result["momentum"] = "NEUTRAL"
                    result["rotation"] = "NEUTRAL"

        except Exception:
            pass
        return result


# ═══════════════════════════════════════════════════════════════════
# BREAKOUT RETEST
# ═══════════════════════════════════════════════════════════════════
class BreakoutRetestDetector:
    """Detect breakout + pullback to level + hold = confirmed breakout retest."""

    @staticmethod
    def detect(df: pd.DataFrame, lookback: int = 30) -> Dict:
        result = {"detected": False, "type": None, "level": None,
                  "status": "NO_BREAKOUT", "description": ""}
        if len(df) < lookback + 10:
            return result

        data = df.tail(lookback + 10).reset_index(drop=True)
        close = float(data["close"].iloc[-1])

        # Find resistance (highest high before recent breakout)
        first_half = data.iloc[:lookback]
        resistance = float(first_half["high"].max())
        support = float(first_half["low"].min())

        # Check for bullish breakout + retest
        # 1. Price broke above resistance
        broke_above = False
        for i in range(lookback, len(data)):
            if data["close"].iloc[i] > resistance:
                broke_above = True
                break

        if broke_above:
            # 2. Check if price pulled back to resistance (now support)
            touched_level = False
            held = False
            for j in range(i+1, len(data)):
                if abs(float(data["low"].iloc[j]) - resistance) / resistance * 100 < 2:
                    touched_level = True
                    # 3. Check if it held (closed above the level)
                    if float(data["close"].iloc[j]) > resistance:
                        held = True

            if touched_level and held:
                result["detected"] = True
                result["type"] = "BULLISH_RETEST"
                result["level"] = round(resistance, 2)
                result["status"] = "CONFIRMED"
                result["description"] = f"Breakout above ₹{resistance:.0f} → pullback → held = confirmed support"
            elif touched_level:
                result["detected"] = True
                result["type"] = "BULLISH_RETEST"
                result["level"] = round(resistance, 2)
                result["status"] = "TESTING"
                result["description"] = f"Breakout above ₹{resistance:.0f} → retesting now"
            elif broke_above:
                result["type"] = "BREAKOUT_NO_RETEST"
                result["level"] = round(resistance, 2)
                result["status"] = "EXTENDED"
                result["description"] = f"Broke above ₹{resistance:.0f} but no retest yet — extended"

        return result


# ═══════════════════════════════════════════════════════════════════
# VOLATILITY REGIME
# ═══════════════════════════════════════════════════════════════════
class VolatilityRegime:
    """Detect high/low/normal volatility environment for position sizing."""

    @staticmethod
    def detect(df: pd.DataFrame, short: int = 10, long: int = 60) -> Dict:
        if len(df) < long + 5:
            return {"regime": "UNKNOWN", "vol_ratio": 0, "suggestion": ""}

        # Use close-to-close returns for volatility
        rets = df["close"].pct_change().dropna()
        vol_short = float(rets.tail(short).std()) * 100
        vol_long = float(rets.tail(long).std()) * 100
        ratio = vol_short / vol_long if vol_long > 0 else 1

        if ratio > 1.5:
            regime = "HIGH_VOL"
            suggestion = "Reduce position size — volatile environment. Use wider stops."
        elif ratio < 0.6:
            regime = "LOW_VOL"
            suggestion = "Compression phase — expect breakout. Consider tighter stops."
        else:
            regime = "NORMAL"
            suggestion = "Standard volatility — normal position sizing."

        return {
            "regime": regime,
            "vol_short": round(vol_short, 3),
            "vol_long": round(vol_long, 3),
            "vol_ratio": round(ratio, 2),
            "suggestion": suggestion,
        }


def _check_seasonality(symbol):
    """Soft check: is the CURRENT month historically bullish for this stock?
    Uses Jaimin's existing rule: avg_return >= 1.0% AND win_rate >= 55%.
    Returns (pass_bool, label). Never blocks entry — informational only.

    Queries india.monthly_returns directly (Postgres equivalent of the
    Streamlit project's seasonality.py::get_stock_seasonality) rather than
    importing that module, which isn't ported yet.
    """
    try:
        cur_month = datetime.now().month
        with engine.connect() as con:
            df = pd.read_sql(
                text("SELECT ret_pct FROM india.monthly_returns "
                     "WHERE symbol=:symbol AND month=:month AND ret_pct IS NOT NULL "
                     "AND (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)"),
                con, params={"symbol": symbol, "month": cur_month})
        if len(df) == 0:
            return None, "no data"
        avg = float(df["ret_pct"].mean())
        wr = float((df["ret_pct"] > 0).sum() / len(df) * 100)
        ok = (avg >= 1.0 and wr >= 55)
        return ok, f"{avg:+.1f}% / {wr:.0f}% win"
    except Exception:
        return None, "n/a"
