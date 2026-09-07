"""Top-level Smart Engine pipeline entry point. Ported verbatim from the
Streamlit project's smart_engine.py `full_analysis()` + `_resample_weekly()`
— this is exactly what the verdict-cache layer calls (see the FastAPI port
plan): `full_analysis(symbol, df, config)` stays a pure function (DataFrame
in, dict out), no DB access of its own.

Not ported here (Trade-Setup-tab / multi-timeframe-orchestration specific,
not part of full_analysis()'s call graph — confirmed by grepping every
call site in the original file): _combine_alignment, map_structure_mtf,
the module-level _check_rsi_divergence/_check_inside_candle/
_check_shrinking_candles/_check_fo/_check_delivery/_detect_consolidation/
_calc_trade_levels/_multi_tf_ranges helpers, the swing_entry_check /
support_reversal_check / resistance_reversal_check families, and all
render_* functions (those take Streamlit's `st` as a parameter).
"""
from __future__ import annotations

import pandas as pd
from typing import Dict

from app.engines.smart_engine.signal_engine import SmartSignalEngine
from app.engines.smart_engine.trade_setup import TradeSetupGenerator


def _resample_weekly(daily_df):
    """Daily df -> weekly OHLCV (W-FRI), matching the original's pattern."""
    _dc = "DATE" if "DATE" in daily_df.columns else "date"
    d = daily_df.copy()
    d[_dc] = pd.to_datetime(d[_dc])
    d = d.set_index(_dc)
    wk = d.resample("W-FRI").agg({
        "open": "first", "high": "max", "low": "min",
        "close": "last", "volume": "sum"}).dropna(subset=["close"]).reset_index()
    return wk


def roll_levels(frame: pd.DataFrame | None, price: float, n: int) -> Dict:
    """Rolling recent high/low over the last `n` bars of `frame` as a
    support/resistance pair relative to `price`. Absolute high/low in a
    recent window is robust vs. clustered pivots. If price is above all
    recent highs -> "at highs" (res_athigh); below all lows -> at_low.
    Module-level (not a full_analysis()-only closure) so it can be reused
    against intraday frames for 1H/15m levels — same function, different
    input data, not a second implementation."""
    out = {"sup": None, "res": None, "res_athigh": False, "sup_atlow": False}
    if frame is None or len(frame) == 0:
        return out
    t = frame.tail(n)
    hi = float(t["high"].max())
    lo = float(t["low"].min())
    if hi > price:
        out["res"] = hi
    else:
        out["res_athigh"] = True
    if lo < price:
        out["sup"] = lo
    else:
        out["sup_atlow"] = True
    return out


def full_analysis(symbol: str, df: pd.DataFrame = None, config: Dict = None) -> Dict:
    if df is None or len(df) < 30:
        return {"error": "Insufficient data"}

    analysis = SmartSignalEngine.analyze(df, config=config, symbol=symbol)
    setups = TradeSetupGenerator.generate_all(df, analysis, config=config)
    analysis["trade_setups"] = setups

    # ── Action Summary levels: rolling recent high/low (Daily 20d + Weekly 8wk) ──
    try:
        _price = float(df["close"].iloc[-1])
        _wdf = _resample_weekly(df)
        analysis["action_levels"] = {
            "price": _price,
            "daily": roll_levels(df, _price, 20),
            "weekly": roll_levels(_wdf, _price, 12),
        }
    except Exception:
        analysis["action_levels"] = {"price": None,
                                     "daily": {"sup": None, "res": None, "res_athigh": False, "sup_atlow": False},
                                     "weekly": {"sup": None, "res": None, "res_athigh": False, "sup_atlow": False}}
    return analysis
