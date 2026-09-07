"""TradeSetupGenerator — ported verbatim from the Streamlit project's
smart_engine.py. Pure logic, no DB/RSI dependencies of its own — it only
reads the `analysis` dict SmartSignalEngine.analyze() already produced.
Long-only by design (direction=BUY on the swing/positional paths);
best_fit is often NONE. No changes from the original.
"""
from __future__ import annotations

from typing import Dict

from app.engines.smart_engine.config import CONFIG


class TradeSetupGenerator:

    @staticmethod
    def generate_all(df, analysis, config=None):
        cfg = {**CONFIG, **(config or {})}
        close = round(float(df["close"].iloc[-1]), 2)
        setups = {}
        setups["swing"] = TradeSetupGenerator._swing(df, analysis, cfg, close)
        setups["positional"] = TradeSetupGenerator._positional(df, analysis, cfg, close)
        setups["reversal"] = TradeSetupGenerator._reversal(df, analysis, cfg, close)
        setups["intraday"] = TradeSetupGenerator._intraday(df, analysis, cfg, close)

        # Adjust stops/targets using F&O OI walls when available
        fo = analysis.get("fo_analysis", {})
        if fo.get("is_fo_stock"):
            for key in ["swing", "positional", "reversal", "intraday"]:
                TradeSetupGenerator._adjust_for_fo(setups[key], fo, close, cfg)

        # Best fit = highest fit_score among SUITABLE setups
        suitable = {k: v for k, v in setups.items() if v["fit"] not in ("NOT_SUITABLE", "REJECTED")}
        setups["best_fit"] = max(suitable, key=lambda k: suitable[k]["fit_score"]) if suitable else "NONE"

        # F&O summary for the stock
        setups["fo_available"] = fo.get("is_fo_stock", False)
        if fo.get("is_fo_stock"):
            setups["fo_summary"] = {
                "oi_signal": fo.get("oi_buildup", {}).get("signal", "?"),
                "pcr": fo.get("pcr", {}).get("value"),
                "iv": fo.get("iv", {}).get("value"),
                "iv_signal": fo.get("iv", {}).get("signal"),
                "max_pain": fo.get("max_pain", {}).get("level"),
                "call_wall": fo.get("oi_walls", {}).get("call_wall", {}).get("strike") if fo.get("oi_walls", {}).get("call_wall") else None,
                "put_wall": fo.get("oi_walls", {}).get("put_wall", {}).get("strike") if fo.get("oi_walls", {}).get("put_wall") else None,
            }

        return setups

    @staticmethod
    def _adjust_for_fo(setup, fo, close, cfg):
        """Adjust stop/target using F&O OI walls if they provide better levels."""
        if setup["fit"] in ("NOT_SUITABLE", "REJECTED") or not setup.get("entry"):
            return

        put_wall = fo.get("oi_walls", {}).get("put_wall", {})
        call_wall = fo.get("oi_walls", {}).get("call_wall", {})

        if setup.get("direction") == "BUY":
            # Put wall as potential stop (F&O-derived support)
            if put_wall and put_wall.get("strike"):
                pw = float(put_wall["strike"])
                # Use put wall as stop if it's below entry and tighter than current stop
                if setup["stop"] and pw < close and pw > setup["stop"]:
                    setup["stop"] = round(pw * 0.995, 2)  # just below put wall
                    setup["rules_passed"].append(f"F&O: Stop adjusted to put wall ₹{pw}")

            # Call wall as potential target (F&O-derived resistance)
            if call_wall and call_wall.get("strike"):
                cw = float(call_wall["strike"])
                if cw > close:
                    setup["fo_target"] = round(cw, 2)
                    setup["rules_passed"].append(f"F&O: Call wall target ₹{cw}")

        elif setup.get("direction") == "SELL":
            if call_wall and call_wall.get("strike"):
                cw = float(call_wall["strike"])
                if setup["stop"] and cw > close and cw < setup["stop"]:
                    setup["stop"] = round(cw * 1.005, 2)
                    setup["rules_passed"].append(f"F&O: Stop adjusted to call wall ₹{cw}")

        # Recalculate R:R after adjustment
        if setup.get("entry") and setup.get("stop") and setup.get("target"):
            setup["rr"] = TradeSetupGenerator._compute_rr(setup["entry"], setup["stop"], setup["target"])

    @staticmethod
    def _make_setup(trade_type):
        return {"type": trade_type, "fit": "NOT_SUITABLE", "fit_score": 0,
                "entry": None, "stop": None, "target": None, "rr": None,
                "direction": None, "rules_passed": [], "rules_failed": [],
                "signal_type": "NO_SETUP"}

    @staticmethod
    def _compute_rr(entry, stop, target):
        if not all([entry, stop, target]): return 0
        risk = abs(entry - stop)
        reward = abs(target - entry)
        return round(reward / risk, 2) if risk > 0 else 0

    @staticmethod
    def _swing(df, analysis, cfg, close):
        s = TradeSetupGenerator._make_setup("SWING")
        struct = analysis.get("structure", {})
        fib = analysis.get("fibonacci", {})
        pb = analysis.get("pullback", {})
        rs = analysis.get("relative_strength", {})
        deliv = analysis.get("delivery", {})
        ind = analysis.get("indicators", {})
        fib_zone = fib.get("current_zone", {})
        score = 0

        # MUST: Structure
        if struct.get("bias") == "BULLISH" and struct.get("confidence", 0) >= 40:
            score += 15; s["direction"] = "BUY"; s["rules_passed"].append("S1: Bullish structure ✅")
        else:
            s["rules_failed"].append("S1: No bullish structure ❌"); return s

        # MUST: Near level or Fib zone
        if fib_zone.get("zone") in ("GOLDEN_ZONE", "SHALLOW_PULLBACK"):
            score += 12; s["rules_passed"].append(f"S3: {fib_zone['zone']} ✅")
        elif fib_zone.get("zone") == "DEEP_PULLBACK":
            score += 3; s["rules_passed"].append("S3: Deep pullback ⚠")
        else:
            s["rules_failed"].append("S3: Not in Fib zone ❌")

        # MUST: Delivery accumulation
        if deliv.get("accum_5d") or deliv.get("accum_10d"):
            score += 12; s["rules_passed"].append("S5: Delivery accumulation ✅")
        else:
            s["rules_failed"].append("S5: No delivery accumulation ❌"); s["fit"] = "NOT_SUITABLE"; return s

        # RSI
        rsi = ind.get("rsi")
        if rsi and cfg["rsi_buy_low"] <= rsi <= cfg["rsi_buy_high"]:
            score += 8; s["rules_passed"].append(f"S4: RSI {rsi} in buy zone ✅")
        elif rsi and rsi > cfg["rsi_sell_high"]:
            score -= 5; s["rules_failed"].append(f"S4: RSI {rsi} overbought ❌")

        # RS
        if rs.get("rs_grade") in ("STRONG", "MODERATE"):
            score += 6; s["rules_passed"].append(f"S7: RS {rs['rs_grade']} ✅")
        elif rs.get("rs_grade") == "LAGGARD":
            score -= 5; s["rules_failed"].append("S7: Lagging Nifty ❌")

        # ADX
        adx = ind.get("adx")
        if adx and adx > cfg["adx_min_trend"]:
            score += 4; s["rules_passed"].append(f"S9: ADX {adx} ✅")

        # Pullback quality
        if pb.get("quality") in ("HIGH", "MEDIUM"):
            score += 4; s["rules_passed"].append(f"S10: Pullback {pb['quality']} ✅")
        elif pb.get("quality") == "POOR":
            score -= 8; s["rules_failed"].append("S10: POOR pullback ❌")

        # Entry/Stop/Target (Fix #10: round all)
        fib_levels = fib.get("levels", {})
        s["entry"] = round(fib_zone.get("nearest_level", {}).get("price", close) if fib_zone.get("nearest_level") else close, 2)
        s["stop"] = round(struct["latest_sl"] * 0.99, 2) if struct.get("latest_sl") else round(close * 0.97, 2)
        s["target"] = round(struct["latest_sh"], 2) if struct.get("latest_sh") else round(close * 1.06, 2)
        s["rr"] = TradeSetupGenerator._compute_rr(s["entry"], s["stop"], s["target"])

        # Fix #3: HARD R:R filter
        if s["rr"] < cfg["rr_swing"]:
            s["rules_failed"].append(f"R:R {s['rr']} < {cfg['rr_swing']} ❌")
            s["fit"] = "REJECTED"
            s["fit_score"] = 0
            return s

        s["rules_passed"].append(f"R:R {s['rr']} ✅")
        s["signal_type"] = analysis.get("signal_type", "SETUP_READY")
        if score >= 45: s["fit"] = "BEST_FIT"
        elif score >= 30: s["fit"] = "GOOD_FIT"
        elif score >= 15: s["fit"] = "MODERATE_FIT"
        s["fit_score"] = score
        return s

    @staticmethod
    def _positional(df, analysis, cfg, close):
        s = TradeSetupGenerator._make_setup("POSITIONAL")
        struct = analysis.get("structure", {})
        rs = analysis.get("relative_strength", {})
        deliv = analysis.get("delivery", {})
        score = 0

        if struct.get("bias") != "BULLISH":
            s["rules_failed"].append("P1: Not bullish ❌"); return s
        score += 12; s["direction"] = "BUY"; s["rules_passed"].append("P1: Bullish ✅")

        if len(df) >= 50:
            ema50 = round(float(df["close"].ewm(span=50, adjust=False).mean().iloc[-1]), 2)
            if close > ema50:
                score += 8; s["rules_passed"].append("P2: Above EMA50 ✅")
            else:
                s["rules_failed"].append("P2: Below EMA50 ❌")

        # Multi-window delivery (MUST for positional)
        if deliv.get("accum_10d") or deliv.get("accum_20d"):
            score += 12; s["rules_passed"].append("P3: Multi-week delivery accumulation ✅")
        else:
            s["rules_failed"].append("P3: No sustained delivery ❌"); s["fit"] = "NOT_SUITABLE"; return s

        if rs.get("rs_grade") in ("STRONG", "MODERATE"):
            score += 8; s["rules_passed"].append(f"P7: RS {rs['rs_grade']} ✅")

        s["entry"] = close
        atr = round(float((df["high"] - df["low"]).tail(14).mean()), 2)
        weekly_support = round(float(df["low"].tail(20).min()), 2)
        s["stop"] = round(min(weekly_support * 0.99, close - 2 * atr), 2)
        s["target"] = round(close + 4.5 * atr, 2)
        s["rr"] = TradeSetupGenerator._compute_rr(s["entry"], s["stop"], s["target"])

        if s["rr"] < cfg["rr_positional"]:
            s["rules_failed"].append(f"R:R {s['rr']} < {cfg['rr_positional']} ❌")
            s["fit"] = "REJECTED"; s["fit_score"] = 0; return s

        s["rules_passed"].append(f"R:R {s['rr']} ✅")
        s["signal_type"] = "SETUP_READY"
        if score >= 35: s["fit"] = "BEST_FIT"
        elif score >= 22: s["fit"] = "GOOD_FIT"
        elif score >= 12: s["fit"] = "MODERATE_FIT"
        s["fit_score"] = score
        return s

    @staticmethod
    def _reversal(df, analysis, cfg, close):
        s = TradeSetupGenerator._make_setup("REVERSAL")
        ind = analysis.get("indicators", {})
        sweeps = analysis.get("liquidity_sweeps", [])
        score = 0

        h52 = round(float(df["high"].tail(252).max()), 2)
        l52 = round(float(df["low"].tail(252).min()), 2)
        dist_h = abs(close - h52) / h52 * 100
        dist_l = abs(close - l52) / l52 * 100

        if dist_h < cfg["level_proximity_pct"]:
            score += 12; s["direction"] = "SELL"
            s["rules_passed"].append(f"R1: Near 52W high ({dist_h:.1f}%) ✅")
        elif dist_l < cfg["level_proximity_pct"] * 2:
            score += 12; s["direction"] = "BUY"
            s["rules_passed"].append(f"R1: Near 52W low ({dist_l:.1f}%) ✅")
        else:
            s["rules_failed"].append("R1: Not at extreme ❌"); return s

        rsi = ind.get("rsi")
        if rsi and rsi >= cfg["rsi_sell_low"] and s["direction"] == "SELL":
            score += 10; s["rules_passed"].append(f"R2: RSI {rsi} overbought ✅")
        elif rsi and rsi <= 35 and s["direction"] == "BUY":
            score += 10; s["rules_passed"].append(f"R2: RSI {rsi} oversold ✅")

        if len(df) >= 20:
            vol_r = float(df["volume"].iloc[-1]) / float(df["volume"].tail(20).mean())
            if vol_r >= cfg["vol_climax"]:
                score += 8; s["rules_passed"].append(f"R3: Volume climax {vol_r:.1f}x ✅")

        confirmed = [sw for sw in sweeps if sw["confirmed"]]
        if confirmed:
            score += 6; s["rules_passed"].append("R: Confirmed sweep ✅")

        atr = round(float((df["high"] - df["low"]).tail(14).mean()), 2)
        s["entry"] = close
        struct = analysis.get("structure", {})
        if s["direction"] == "SELL":
            s["stop"] = round(h52 * 1.01, 2)
            s["target"] = round(struct.get("latest_sl") or close - 3*atr, 2)
        else:
            s["stop"] = round(l52 * 0.99, 2)
            s["target"] = round(struct.get("latest_sh") or close + 3*atr, 2)

        s["rr"] = TradeSetupGenerator._compute_rr(s["entry"], s["stop"], s["target"])
        if s["rr"] < cfg["rr_reversal"]:
            s["rules_failed"].append(f"R:R {s['rr']} < {cfg['rr_reversal']} ❌")
            s["fit"] = "REJECTED"; s["fit_score"] = 0; return s

        s["rules_passed"].append(f"R:R {s['rr']} ✅")
        if score >= 28: s["fit"] = "BEST_FIT"
        elif score >= 18: s["fit"] = "GOOD_FIT"
        elif score >= 10: s["fit"] = "MODERATE_FIT"
        s["fit_score"] = score
        return s

    @staticmethod
    def _intraday(df, analysis, cfg, close):
        s = TradeSetupGenerator._make_setup("INTRADAY")
        score = 0

        turnover = round(close * float(df["volume"].iloc[-1]) / 1e7, 1)
        if turnover < cfg["intraday_min_turnover_cr"]:
            s["rules_failed"].append(f"I1: Turnover ₹{turnover}Cr < ₹{cfg['intraday_min_turnover_cr']}Cr ❌")
            return s
        score += 8; s["rules_passed"].append(f"I1: Turnover ₹{turnover}Cr ✅")

        if len(df) >= 20:
            vol_r = float(df["volume"].iloc[-1]) / float(df["volume"].tail(20).mean())
            if vol_r >= cfg["vol_surge"]:
                score += 8; s["rules_passed"].append(f"I2: Volume {vol_r:.1f}x ✅")

        atr = round(float((df["high"] - df["low"]).tail(14).mean()), 2) if len(df) >= 14 else close * 0.015
        atr_pct = round(atr / close * 100, 1)
        if atr_pct >= cfg["intraday_min_atr_pct"]:
            score += 8; s["rules_passed"].append(f"I3: ATR {atr_pct}% ✅")
        else:
            s["rules_failed"].append(f"I3: ATR {atr_pct}% too tight ❌")

        deliv = analysis.get("delivery", {})
        if deliv.get("shock"):
            score += 5; s["rules_passed"].append("I5: Delivery shock ✅")

        last = df.iloc[-1]
        s["orb_high"] = round(float(last["high"]), 2)
        s["orb_low"] = round(float(last["low"]), 2)
        s["vwap_anchor"] = round((float(last["high"]) + float(last["low"]) + float(last["close"])) / 3, 2)

        struct = analysis.get("structure", {})
        if struct.get("bias") == "BULLISH":
            s["direction"] = "BUY"; s["entry"] = s["orb_high"]
            s["stop"] = s["orb_low"]; s["target"] = round(close + atr, 2)
        elif struct.get("bias") == "BEARISH":
            s["direction"] = "SELL"; s["entry"] = s["orb_low"]
            s["stop"] = s["orb_high"]; s["target"] = round(close - atr, 2)
        else:
            s["direction"] = "NEUTRAL"; s["entry"] = close
            s["stop"] = round(close * 0.985, 2); s["target"] = round(close * 1.015, 2)

        s["rr"] = TradeSetupGenerator._compute_rr(s["entry"], s["stop"], s["target"])
        if s["rr"] < 1.0:
            s["rules_failed"].append(f"R:R {s['rr']} < 1.0 ❌")
            s["fit"] = "REJECTED"; s["fit_score"] = 0; return s

        if score >= 22: s["fit"] = "BEST_FIT"
        elif score >= 14: s["fit"] = "GOOD_FIT"
        elif score >= 8: s["fit"] = "MODERATE_FIT"
        s["fit_score"] = score
        return s
