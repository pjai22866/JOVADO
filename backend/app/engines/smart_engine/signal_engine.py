"""SmartSignalEngine — the orchestrator. Ported verbatim from the
Streamlit project's smart_engine.py, with one change: the inline RSI
computation (originally `.ewm(span=14, adjust=False)`, an approximation)
now calls the single-source-of-truth app.engines.indicators.rsi (true
Wilder's smoothing). ADX/DI is untouched — it was not one of the 3
duplicated RSI implementations and is out of scope for the RSI
consolidation.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from typing import Dict

from app.engines.indicators.rsi import rsi as _wilder_rsi
from app.domains.delivery_windows import dated_delivery_frame, weighted_frame_average, percentage_signal_allowed
from app.engines.smart_engine.config import CONFIG
from app.engines.smart_engine.analyzers import (
    MarketRegimeDetector, SwingStructureAnalyzer, FibonacciEngine,
    PullbackAnalyzer, FairValueGapDetector, LiquiditySweepDetector,
    RelativeStrengthEngine, SectorRelativeStrength, FOAnalyzer,
    ATRAnalyzer, WeeklyTrendAnalyzer, EMAAlignmentChecker,
    RSIDivergenceDetector, OBVDivergenceDetector, VolumeProfileAnalyzer,
    InstitutionalScore, TrendEfficiency, AnchoredVWAP, BBCompression,
    SectorRotation, BreakoutRetestDetector, VolatilityRegime,
    _check_seasonality,
)


def _delivery_confluence(df, cfg, result):
    deliv_score = 0
    deliv_info = {"accum_5d": False, "accum_10d": False, "accum_20d": False,
                  "shock": False, "windows": {}}

    ddf = dated_delivery_frame(df) if "deliv_pct" in df.columns else pd.DataFrame()
    avg_d = weighted_frame_average(ddf, 20) if not ddf.empty else None
    deliv_info["method"] = "VOLUME_WEIGHTED"
    deliv_info["status"] = "READY" if avg_d is not None and percentage_signal_allowed(ddf) else "PENDING_OR_NOT_APPLICABLE"
    if avg_d is not None and percentage_signal_allowed(ddf):

        for window_name, window_days in [("5d", cfg["delivery_5d_days"]),
                                          ("10d", cfg["delivery_10d_days"]),
                                          ("20d", cfg["delivery_20d_days"])]:
            if len(ddf) >= window_days and ddf["deliv_pct"].tail(window_days).notna().all():
                recent = ddf["deliv_pct"].tail(window_days)
                above = (recent > avg_d).sum()
                ratio = above / window_days
                deliv_info["windows"][window_name] = {
                    "above_avg": int(above), "total": window_days,
                    "ratio": round(ratio, 2), "accumulating": ratio >= cfg["delivery_accum_min_ratio"]}
                if ratio >= cfg["delivery_accum_min_ratio"]:
                    deliv_info[f"accum_{window_name}"] = True

        # Score based on multi-window confluence
        accum_windows = sum(1 for k in ["accum_5d", "accum_10d", "accum_20d"] if deliv_info[k])
        if accum_windows >= 3:
            deliv_score = 12
            result["green_flags"].append(f"✅ Delivery accumulation across ALL windows (5d/10d/20d)")
        elif accum_windows >= 2:
            deliv_score = 8
            result["green_flags"].append(f"✅ Delivery accumulation in {accum_windows}/3 windows")
        elif accum_windows == 1:
            deliv_score = 3
            result["reasoning"].append(f"🟡 Weak delivery — only 1/3 windows showing accumulation")
        else:
            # C1 FIX: "not accumulating" is neutral, not strongly negative.
            # Penalise only genuine weakness = delivery FALLING (recent 5d avg < 20d avg).
            _recent5 = weighted_frame_average(ddf, cfg["delivery_5d_days"])
            if _recent5 is not None and _recent5 < avg_d:
                deliv_score = -8
                result["red_flags"].append(f"🔴 Delivery falling (recent < 20d avg) — distribution")
            else:
                deliv_score = 0
                result["reasoning"].append(f"➖ No delivery accumulation (neutral, not falling)")

        # P5b: 5d-vs-20d delivery trend (replaces noisy 1-day shock)
        if len(ddf) >= 5:
            _d5 = weighted_frame_average(ddf, 5)
            if _d5 is not None and _d5 > avg_d * 1.2:
                deliv_score += 2
                deliv_info["shock"] = True
                result["green_flags"].append(f"⚡ Delivery rising (5d {_d5:.1f}% vs 20d {avg_d:.1f}%)")

    return deliv_score, deliv_info



class SmartSignalEngine:

    @staticmethod
    def analyze(df: pd.DataFrame, config: Dict = None, symbol: str = None) -> Dict:
        cfg = {**CONFIG, **(config or {})}
        result = {"symbol": None, "price": None, "structure": None, "fibonacci": None,
                  "pullback": None, "fvg": None, "liquidity_sweeps": None,
                  "relative_strength": None, "delivery": None, "indicators": None,
                  "market_regime": None, "sector_rs": None, "fo_analysis": None,
                  "atr_analysis": None, "weekly_analysis": None, "ema_alignment": None,
                  "rsi_divergence": None, "volume_profile": None, "institutional": None,
                  "trend_efficiency": None, "anchored_vwap": None, "bb_compression": None,
                  "sector_rotation": None, "breakout_retest": None, "volatility_regime": None,
                  "score": 0, "max_score": 90, "signal": "HOLD",
                  "signal_type": "NONE", "confidence": 0, "confidence_band": "LOW",
                  "reasoning": [], "red_flags": [], "green_flags": []}

        if len(df) < 30:
            result["reasoning"].append("Insufficient data (< 30 bars)")
            return result

        close = round(float(df["close"].iloc[-1]), 2)
        result["price"] = close
        result["symbol"] = symbol

        # ── FIX #9: MARKET REGIME GATE ────────────────────────────
        regime = MarketRegimeDetector.get_regime(cfg)
        result["market_regime"] = regime
        regime_penalty = 0
        if regime["trend"] == "BEARISH":
            regime_penalty = -3  # P4: -5 -> -3 (symmetric)
            result["red_flags"].append(f"🔴 Market regime BEARISH (Nifty {regime.get('nifty_return_20d', '?')}% 20d)")
        elif regime["trend"] == "BULLISH":
            regime_penalty = 3  # P4: 0 -> +3 (bullish tailwind credit)
            result["green_flags"].append(f"✅ Market regime BULLISH (Nifty {regime.get('nifty_return_20d', '?')}% 20d)")

        # ── FIX #1: STRUCTURE (capped +15, freshness decay) ──────
        swing_df = SwingStructureAnalyzer.find_swing_points(df, window=5)
        structure = SwingStructureAnalyzer.classify_structure(swing_df, df_len=len(df))
        bos = SwingStructureAnalyzer.detect_bos(df, swing_df)
        result["structure"] = {**structure, "bos": bos}

        struct_score = 0
        ind_score = 0  # FIX: initialize before TIER-2 indicators use it (was defined too late)
        max_struct = cfg["structure_max_score"]  # 15 (was 25)
        freshness_mult = structure["freshness"] / 100  # 0.1 to 1.0

        if structure["bias"] == "BULLISH" and structure["confidence"] >= 50:
            struct_score = round(max_struct * freshness_mult)
            result["green_flags"].append(f"✅ Bullish {structure['structure']} (freshness {structure['freshness']}%)")
        elif structure["bias"] == "BEARISH" and structure["confidence"] >= 50:
            struct_score = -round(max_struct * freshness_mult)
            result["red_flags"].append(f"🔴 Bearish {structure['structure']}")
        elif structure["bias"] == "BULLISH":
            struct_score = round(7 * freshness_mult)  # P1: weak tier 5 -> 7
            result["reasoning"].append("⚠ Weak bullish structure")
        elif structure["bias"] == "BEARISH":
            struct_score = -round(7 * freshness_mult)  # P1: weak tier 5 -> 7
            result["reasoning"].append("⚠ Weak bearish structure")
        else:
            result["reasoning"].append("➖ Ranging/unclear structure")

        if bos["bos"]:
            bos_pts = 3 if bos["direction"] == "BULLISH" else -3
            struct_score += bos_pts
            flag = f"🔥 {bos['direction']} Break of Structure at ₹{bos['level']}"
            (result["green_flags"] if bos["direction"] == "BULLISH" else result["red_flags"]).append(flag)

        # ── FIX #11: FIBONACCI + REACTION CHECK ──────────────────
        fib_data = {"valid": False}
        fib_zone = {"zone": "UNKNOWN", "reaction_confirmed": False}
        if structure["latest_sh"] and structure["latest_sl"]:
            fib_data = FibonacciEngine.compute_retracement(structure["latest_sl"], structure["latest_sh"])
            if fib_data["valid"]:
                fib_zone = FibonacciEngine.get_current_zone(close, fib_data, df)
        result["fibonacci"] = {**fib_data, "current_zone": fib_zone}

        level_score = 0
        if fib_zone["zone"] == "GOLDEN_ZONE":
            level_score = 10 if fib_zone["reaction_confirmed"] else 6  # P2: 12/7 -> 10/6
            flag = f"{'✅' if fib_zone['reaction_confirmed'] else '🟡'} Golden zone {'+ reaction confirmed' if fib_zone['reaction_confirmed'] else '(no reaction yet)'}"
            result["green_flags" if fib_zone["reaction_confirmed"] else "reasoning"].append(flag)
        elif fib_zone["zone"] == "SHALLOW_PULLBACK":
            level_score = 5
            result["reasoning"].append("Shallow pullback (above 23.6%)")
        elif fib_zone["zone"] == "DEEP_PULLBACK":
            level_score = -3
            result["red_flags"].append("⚠ Deep pullback (61.8-78.6%) — higher risk")
        elif fib_zone["zone"] == "TREND_BROKEN":
            level_score = -10
            result["red_flags"].append("🔴 Below 78.6% — trend likely broken")

        # ── FIX #2: PULLBACK QUALITY (stronger penalty) ──────────
        pullback = PullbackAnalyzer.analyze(df)
        result["pullback"] = pullback
        if pullback["quality"] == "HIGH":
            level_score += 3  # P2: high-quality pullback +5 -> +3
            result["green_flags"].append(f"✅ High-quality pullback ({pullback['score']})")
        elif pullback["quality"] == "POOR":
            # C2 FIX: de-dup — if fib already flagged deep/broken, that same weakness
            # is already penalised; apply only a mild quality penalty. Else soften -15 -> -8.
            if fib_zone["zone"] in ("DEEP_PULLBACK", "TREND_BROKEN"):
                level_score -= 3
                result["red_flags"].append(f"🔴 POOR pullback quality ({pullback['score']}) — mild (fib already penalised)")
            else:
                level_score -= 8
                result["red_flags"].append(f"🔴 POOR pullback quality ({pullback['score']}) — penalty")
        elif pullback["quality"] == "LOW":
            level_score -= 8
            result["red_flags"].append(f"⚠ Low pullback quality ({pullback['score']})")

        # ── FIX #13: FVG (quality filtered) ──────────────────────
        fvgs = FairValueGapDetector.detect(df)
        result["fvg"] = fvgs
        for fvg in fvgs[:2]:  # only top 2 quality FVGs
            dist = abs(close - fvg["midpoint"]) / close * 100
            if dist < cfg["level_proximity_pct"] and fvg["quality"] in ("HIGH", "MEDIUM"):
                level_score += 2
                result["reasoning"].append(f"📊 {fvg['quality']} {fvg['type']} FVG at ₹{fvg['midpoint']} ({fvg['gap_pct']:.1f}% gap)")
                break

        # ── FIX #12: LIQUIDITY SWEEP (confirmation required) ─────
        sweeps = LiquiditySweepDetector.detect(df)
        result["liquidity_sweeps"] = sweeps
        confirmed_sweeps = [s for s in sweeps if s["confirmed"]]
        if confirmed_sweeps:
            latest = confirmed_sweeps[-1]
            pts = 4 if "BULLISH" in latest["type"] else -4
            level_score += pts
            result["green_flags" if pts > 0 else "red_flags"].append(
                f"⚡ CONFIRMED {latest['type']} at ₹{latest['level']}")
        elif sweeps:
            result["reasoning"].append(f"⚡ Unconfirmed sweep detected — waiting for confirmation")

        # ── FIX #6: DELIVERY MULTI-WINDOW (5d/10d/20d) ──────────
        # C2 FIX: floor level_score to prevent penalty stacking to extreme negatives
        level_score = max(level_score, -12)

        deliv_score, deliv_info = _delivery_confluence(df, cfg, result)

        result["delivery"] = deliv_info

        # Volume
        if len(df) >= 20:
            vol_ratio = float(df["volume"].iloc[-1]) / float(df["volume"].tail(20).mean())
            if vol_ratio < cfg["vol_dry"]:
                deliv_score -= 3
                result["red_flags"].append(f"🔇 Volume dry ({vol_ratio:.1f}x avg)")
            elif vol_ratio >= cfg["vol_surge"]:
                deliv_score += 3
                result["green_flags"].append(f"🔥 Volume surge ({vol_ratio:.1f}x avg)")

        # ── TIER 2: RS vs SECTOR ─────────────────────────────────
        sector_rs = SectorRelativeStrength.compute(result.get("symbol", ""), df)
        result["sector_rs"] = sector_rs
        if sector_rs["grade"] == "LEADER":
            deliv_score += 3
            result["green_flags"].append(f"✅ Sector Leader — alpha +{sector_rs['alpha']}% vs {sector_rs['sector']}")
        elif sector_rs["grade"] == "LAGGARD":
            deliv_score -= 3
            result["red_flags"].append(f"🔴 Sector Laggard — underperforming {sector_rs['sector']}")

        # ── TIER 2: COMPREHENSIVE F&O ANALYSIS ────────────────────
        fo_data = FOAnalyzer.full_analysis(result.get("symbol", ""))
        result["fo_analysis"] = fo_data
        if fo_data["is_fo_stock"]:
            # Add F&O score to delivery score (they're related — institutional activity)
            deliv_score += fo_data["fo_score"]
            # Add all F&O flags to green/red flags
            for flag in fo_data["fo_flags"]:
                if flag.startswith("✅") or flag.startswith("⚡"):
                    result["green_flags"].append(flag)
                elif flag.startswith("🔴"):
                    result["red_flags"].append(flag)
                else:
                    result["reasoning"].append(flag)

            # Use OI walls as additional S/R reference
            if fo_data["oi_walls"]["put_wall"]:
                result["reasoning"].append(f"📊 F&O support (put wall): ₹{fo_data['oi_walls']['put_wall'].get('strike', '?')}")
            if fo_data["oi_walls"]["call_wall"]:
                result["reasoning"].append(f"📊 F&O resistance (call wall): ₹{fo_data['oi_walls']['call_wall'].get('strike', '?')}")

            # Max pain as level reference
            if fo_data["max_pain"]["level"]:
                result["reasoning"].append(f"📍 Max pain: ₹{fo_data['max_pain']['level']} (options magnet)")
        else:
            result["reasoning"].append("➖ Not an F&O stock — derivatives data unavailable")

        # ── TIER 2: ATR EXPANSION/CONTRACTION ────────────────────
        atr_data = ATRAnalyzer.analyze(df)
        result["atr_analysis"] = atr_data
        if atr_data["regime"] == "EXPANDING":
            ind_score += 2  # P5a: score ATR expansion (breakout momentum)
            result["green_flags"].append(f"📊 ATR expanding ({atr_data['ratio']:.1f}x) — breakout momentum")
        elif atr_data["regime"] == "CONTRACTING":
            result["reasoning"].append(f"📊 ATR contracting ({atr_data['ratio']:.1f}x) — squeeze building")

        # ── TIER 2: WEEKLY TREND ALIGNMENT ───────────────────────
        weekly = WeeklyTrendAnalyzer.analyze(df)
        result["weekly_analysis"] = weekly
        if weekly["aligned"]:
            struct_score += 3
            result["green_flags"].append(f"✅ Weekly + Monthly aligned BULLISH")
        elif weekly["weekly_trend"] == "BEARISH":
            struct_score -= 4
            result["red_flags"].append(f"🔴 Weekly trend BEARISH — fighting the trend")

        # ── TIER 2: EMA ALIGNMENT ────────────────────────────────
        ema_data = EMAAlignmentChecker.check(df)
        result["ema_alignment"] = ema_data
        if ema_data["alignment"] == "BULLISH_STACK":
            struct_score += 3
            result["green_flags"].append(f"✅ Perfect EMA stack: Price > 20 > 50 > 200")
        elif ema_data["alignment"] == "BEARISH_STACK":
            struct_score -= 3
            result["red_flags"].append(f"🔴 Bearish EMA stack: Price < 20 < 50 < 200")

        # ── TIER 2: RSI DIVERGENCE ───────────────────────────────
        rsi_div = RSIDivergenceDetector.detect(df)
        result["rsi_divergence"] = rsi_div
        if rsi_div["divergence"] == "BULLISH":
            ind_score += 4
            result["green_flags"].append(f"✅ Bullish RSI divergence — {rsi_div['description']}")
        elif rsi_div["divergence"] == "BEARISH":
            ind_score -= 4
            result["red_flags"].append(f"🔴 Bearish RSI divergence — {rsi_div['description']}")

        # ── TIER 2: VOLUME PROFILE ───────────────────────────────
        vol_profile = VolumeProfileAnalyzer.compute(df)
        result["volume_profile"] = vol_profile
        if vol_profile.get("close_near_hvn"):
            level_score += 2
            result["green_flags"].append(f"✅ Near Volume Profile HVN (strong S/R) — POC ₹{vol_profile['poc']}")

        # ── TIER 2: INSTITUTIONAL ACCUMULATION ───────────────────
        inst_score = InstitutionalScore.compute(df)
        result["institutional"] = inst_score
        if inst_score["grade"] == "STRONG_ACCUMULATION":
            deliv_score += 5
            result["green_flags"].append(f"✅ Strong institutional accumulation (score {inst_score['score']})")
        elif inst_score["grade"] == "NO_ACCUMULATION":
            deliv_score -= 3
            result["red_flags"].append(f"🔴 No institutional accumulation detected")

        # ── TIER 3: TREND EFFICIENCY ─────────────────────────────
        trend_eff = TrendEfficiency.compute(df)
        result["trend_efficiency"] = trend_eff
        if trend_eff["grade"] == "HIGH":
            struct_score += 2
            result["green_flags"].append(f"✅ Trend efficiency HIGH ({trend_eff['efficiency']:.2f}) — clean {trend_eff['direction']} move")
        elif trend_eff["grade"] == "VERY_LOW":
            struct_score -= 2
            result["red_flags"].append(f"⚠ Trend efficiency VERY LOW ({trend_eff['efficiency']:.2f}) — choppy/ranging")

        # ── TIER 3: ANCHORED VWAP ───────────────────────────────
        avwap = AnchoredVWAP.compute(df)
        result["anchored_vwap"] = avwap
        if avwap["vwap"] is not None:
            if avwap["diff_pct"] is not None and -1.5 <= avwap["diff_pct"] <= 1.5:
                result["reasoning"].append(f"📍 Near anchored VWAP ₹{avwap['vwap']} — institutional fair value")
            elif avwap["diff_pct"] is not None and avwap["diff_pct"] < -3:
                level_score += 2
                result["green_flags"].append(f"📍 Below anchored VWAP ₹{avwap['vwap']} by {abs(avwap['diff_pct']):.1f}% — discounted")

        # ── TIER 3: BB COMPRESSION ───────────────────────────────
        bb = BBCompression.detect(df)
        result["bb_compression"] = bb
        if bb["squeeze"]:
            result["green_flags"].append(f"📊 BB Squeeze detected — {bb['description']}")
        elif bb["regime"] == "EXPANSION":
            result["reasoning"].append(f"📊 BB Expansion — {bb['description']}")

        # ── TIER 3: SECTOR ROTATION ──────────────────────────────
        sec_rot = SectorRotation.check(result.get("symbol", ""))
        result["sector_rotation"] = sec_rot
        if sec_rot["rotation"] == "ROTATING_IN":
            deliv_score += 2
            result["green_flags"].append(f"🔄 Sector {sec_rot['sector']} ROTATING IN (5d: {sec_rot['sector_5d']:+.1f}%)")
        elif sec_rot["rotation"] == "AVOID":
            deliv_score -= 2
            result["red_flags"].append(f"🔄 Sector {sec_rot['sector']} WEAK — avoid")

        # ── TIER 3: BREAKOUT RETEST ──────────────────────────────
        breakout = BreakoutRetestDetector.detect(df)
        result["breakout_retest"] = breakout
        if breakout["status"] == "CONFIRMED":
            level_score += 4
            result["green_flags"].append(f"✅ Confirmed breakout retest at ₹{breakout['level']} — {breakout['description']}")
        elif breakout["status"] == "TESTING":
            level_score += 2
            result["reasoning"].append(f"👁 Breakout retest in progress at ₹{breakout['level']}")

        # ── TIER 3: VOLATILITY REGIME ────────────────────────────
        vol_regime = VolatilityRegime.detect(df)
        result["volatility_regime"] = vol_regime
        if vol_regime["regime"] == "HIGH_VOL":
            result["red_flags"].append(f"⚠ HIGH volatility ({vol_regime['vol_ratio']:.1f}x normal) — {vol_regime['suggestion']}")
        elif vol_regime["regime"] == "LOW_VOL":
            result["reasoning"].append(f"📊 LOW volatility ({vol_regime['vol_ratio']:.1f}x normal) — {vol_regime['suggestion']}")

        # ── FIX #4: ADX + DIRECTION ──────────────────────────────
        # C3 FIX: do NOT reset ind_score here — it was wiping the RSI-divergence
        # contribution (+/-4) computed just above. ind_score is already initialised
        # to 0 at the structure block, so ADX/DI now ADD to it.
        rsi_val = adx_val = None
        try:
            # RSI — Wilder's smoothing (single source of truth). df is
            # guaranteed >= 30 bars here (guard at top of this function),
            # well past the 15-bar Wilder warmup, so this is always valid.
            rsi_val = round(float(_wilder_rsi(df["close"], 14).iloc[-1]), 1)

            if cfg["rsi_buy_low"] <= rsi_val <= cfg["rsi_buy_high"]:
                ind_score += 2  # P3a: RSI level de-dup +3 -> +2
                result["green_flags"].append(f"✅ RSI {rsi_val} in buy zone")
            elif cfg["rsi_sell_low"] <= rsi_val <= cfg["rsi_sell_high"]:
                ind_score -= 3  # P3a: -4 -> -3
                result["red_flags"].append(f"🔴 RSI {rsi_val} in sell zone")
            elif rsi_val > cfg["rsi_sell_high"]:
                ind_score -= 4  # P3a: -6 -> -4
                result["red_flags"].append(f"🔴 RSI {rsi_val} extremely overbought")

            # ADX + DI direction (Fix #4) — unchanged, not part of the RSI
            # consolidation (this is a separate indicator).
            h, l, c = df["high"].values, df["low"].values, df["close"].values
            pdm = np.maximum(np.diff(h, prepend=h[0]), 0)
            ndm = np.maximum(-np.diff(l, prepend=l[0]), 0)
            pdm[pdm < ndm] = 0; ndm[ndm < pdm] = 0
            atr_s = pd.Series(np.maximum(h[1:]-l[1:], np.maximum(np.abs(h[1:]-c[:-1]), np.abs(l[1:]-c[:-1]))))
            atr14 = atr_s.ewm(span=14, adjust=False).mean()
            pdi = 100 * pd.Series(pdm[1:]).ewm(span=14, adjust=False).mean() / atr14.replace(0, np.nan)
            ndi = 100 * pd.Series(ndm[1:]).ewm(span=14, adjust=False).mean() / atr14.replace(0, np.nan)
            dx = 100 * abs(pdi - ndi) / (pdi + ndi).replace(0, np.nan)
            adx_val = round(float(dx.ewm(span=14, adjust=False).mean().iloc[-1]), 1)
            pdi_val = round(float(pdi.iloc[-1]), 1)
            ndi_val = round(float(ndi.iloc[-1]), 1)

            if adx_val > cfg["adx_min_trend"]:
                if pdi_val > ndi_val:
                    ind_score += 3
                    result["green_flags"].append(f"✅ ADX {adx_val} + DI+ > DI- = bullish trend strength")
                else:
                    ind_score -= 3
                    result["red_flags"].append(f"🔴 ADX {adx_val} + DI- > DI+ = bearish trend strength")
            else:
                result["reasoning"].append(f"➖ ADX {adx_val} — weak/no trend")

            # P3c: MACD removed (redundant with ADX trend; was double-counting)

            result["indicators"] = {"rsi": rsi_val, "adx": adx_val,
                                     "di_plus": pdi_val, "di_minus": ndi_val}
        except Exception:
            result["indicators"] = {"rsi": None, "adx": None}

        # ── FIX #5: RS MANDATORY ─────────────────────────────────
        rs_data = RelativeStrengthEngine.compute(df)
        result["relative_strength"] = rs_data
        rs_cap = False
        if rs_data["rs_grade"] == "STRONG":
            ind_score += 3
            result["green_flags"].append(f"✅ RS Strong — outperforming Nifty by {rs_data['outperformance']:+.1f}%")
        elif rs_data["rs_grade"] == "MODERATE":
            ind_score += 1
        elif rs_data["rs_grade"] == "LAGGARD":
            ind_score -= 5
            rs_cap = True
            result["red_flags"].append(f"🔴 RS Laggard — underperforming Nifty (SCORE CAPPED)")

        # P5d: OBV divergence (+/-2 in ind)
        _obv_div = OBVDivergenceDetector.detect(df)
        result["obv_divergence"] = _obv_div
        if _obv_div["divergence"] == "BULLISH":
            ind_score += 2
            result["green_flags"].append(f"✅ Bullish OBV divergence — {_obv_div['description']}")
        elif _obv_div["divergence"] == "BEARISH":
            ind_score -= 2
            result["red_flags"].append(f"🔴 Bearish OBV divergence — {_obv_div['description']}")

        # P3b: cap ind_score to +/-12 (limits indicator double-counting)
        ind_score = max(-12, min(12, ind_score))

        # P5c: seasonality scored +/-1 (symmetric)
        _sea_ok, _sea_lbl = _check_seasonality(symbol)
        _season_score = 0
        if _sea_ok is True:
            _season_score = 1
            result["green_flags"].append(f"✅ Seasonality favourable ({_sea_lbl})")
        elif _sea_ok is False:
            _season_score = -1
            result["reasoning"].append(f"➖ Seasonality unfavourable ({_sea_lbl})")

        # ── FINAL SCORE ──────────────────────────────────────────
        total = struct_score + level_score + deliv_score + ind_score + regime_penalty + _season_score

        # Fix #5: Cap score if RS is laggard
        if rs_cap and total > 5:
            total = 5
            result["reasoning"].append("⚠ Score capped due to RS Laggard status")

        # Fix #7: Banded confidence (not linear)
        if total >= 30:    conf, band = min(95, 70 + total), "VERY_HIGH"
        elif total >= 18:  conf, band = min(80, 55 + total), "HIGH"
        elif total >= 8:   conf, band = min(65, 40 + total), "MODERATE"
        elif total >= 0:   conf, band = max(20, 30 + total), "LOW"
        else:              conf, band = max(5, 25 + total), "VERY_LOW"

        result["score"] = total
        result["confidence"] = conf
        result["confidence_band"] = band

        # Fix #8: Setup vs Trigger separation
        if total >= 25:
            result["signal"] = "STRONG_BUY"
            result["signal_type"] = "TRIGGER" if fib_zone.get("reaction_confirmed") else "SETUP_READY"
        elif total >= 12:
            result["signal"] = "BUY"
            result["signal_type"] = "TRIGGER" if fib_zone.get("reaction_confirmed") else "SETUP_READY"
        elif total >= -5:
            result["signal"] = "HOLD"
            result["signal_type"] = "NO_SETUP"
        elif total >= -18:
            result["signal"] = "SELL"
            result["signal_type"] = "SETUP_READY"
        else:
            result["signal"] = "STRONG_SELL"
            result["signal_type"] = "TRIGGER"

        # Summary
        result["reasoning"].insert(0,
            f"Score {total}/{result['max_score']} | {result['signal']} ({result['signal_type']}) | "
            f"Confidence {conf}% ({band}) | "
            f"🟢 {len(result['green_flags'])} green · 🔴 {len(result['red_flags'])} red")

        return result
