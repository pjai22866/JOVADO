"""Multi-timeframe trend analysis for a single stock: 15m/1H/Daily/Weekly/
Monthly, 3 independent checks each (S/R proximity, consolidation
tightness, volume confirmation), combined per-timeframe with explicit
AND-logic -- never a blended score, matching the project's no-composite-
score rule and TAOS's own stage_b_v2/weekly_structure.py::
_derive_expansion_readiness precedent ("Explicit AND-logic only - NOT a
score").

THRESHOLD PROVENANCE (investigated and reported before this was built,
per the project's investigate-before-code discipline -- every threshold
below carries a `confidence` field in its own check's response so the
frontend can visibly flag anything short of "proven" rather than
presenting it as settled, same discipline
`taos/levels_v2.py`'s own header holds itself to):

  S/R proximity
    15m/1h/1d/1w -- PROVEN. Ported directly from
      taos/levels_v2.py's TF_CONFIG (Jaimin's own multi-window
      rolling-extremes method, swept against his own hand-drawn chart
      levels: 15m 0.5%, 1h 1.2%, day 1.2%+21SMA, week 2.0%/cap 30%).
    1m (monthly) -- EXTRAPOLATED. levels_v2.py has no monthly config at
      all. Continues the existing loosening pattern one more step
      (2.0% -> 3.5%, cap 30% -> 45%) -- NOT validated against real
      charts the way the other four were; levels_v2.py's own header is
      explicit that a guessed config here "would be the same mistake as
      a guessed level."

    Cross-timeframe confluence (chart-only flag, 2026-08-22) -- a 15m/1h/
      1d level is marked `confluent: true` when it sits within a HIGHER
      timeframe's own _SR_CLUSTER_TOL of one of that timeframe's zones
      (see _mark_confluence below). Reuses each timeframe's own already-
      set tolerance rather than a new cross-TF number.

  Consolidation tightness
    1w/1m -- PROVEN. Ported from stage_b_v2/weekly_structure.py and
      monthly_context.py's own first-half-vs-second-half range-
      compression check (weekly: 8wk window, 10% max range, <=2 erratic;
      monthly: 6mo window, 25% max range, <=1 erratic).
    15m/1h/1d -- the TECHNIQUE (N-bar range / ATR(period)) is ported from
      the vcp-screener skill's own "right_side_range_ratio" metric, which
      is itself a daily-bar formula (15-bar range / ATR(50)) -- so 1d is
      closer to a direct port than an extrapolation. 1h reapplies the
      identical ratio at hourly bars; 15m widens the window slightly
      (20 bars) since 15m is noisier. The PASS/FAIL cutoff (ratio <= 2.0)
      is this file's own choice -- vcp-screener reports the raw ratio to
      a scorer and never hardcodes a cutoff. NEW, unvalidated.

  Volume confirmation
    1d -- PROVEN. Ported from stage_b_v2/daily_trigger.py's
      _check_volume_confirmation (1.5x the 20-period average).
    15m/1h/1w/1m -- NEW. The 1.5x ratio is carried over unchanged
      (relative-volume-vs-own-average is already timeframe-normalized,
      no reason to rescale the multiple itself), but the averaging
      window is adapted per timeframe (weekly/monthly borrow their own
      compression windows -- 8/6 -- from weekly_structure.py/
      monthly_context.py for internal consistency; 15m/1h just carry
      over daily's 20-bar convention). Unvalidated.

  ADX (trend strength) -- period 14, Wilder's own original (1978)
    convention, corroborated by TAOS's ai_technical_engine.py::
    AISignalGenerator, which independently defaults adx_threshold=25.
    That file's own _calculate_adx() is mislabeled, though -- its
    docstring says "Wilder's ADX" but it smooths with a plain
    .rolling().mean(), not true Wilder recursive smoothing. Reusing
    Quantora's own already-correct app/engines/indicators/rsi.py::
    _wilder_smooth() for the DI+/DI-/DX/ADX chain instead of porting
    TAOS's simplified version. >25 -> healthy (trending), <25 ->
    neutral (weak/borderline). Marked "new" like everything below --
    the numbers have real external pedigree, but the check itself has
    never run against Quantora data.

  RSI ("room to move", not raw overbought/oversold) -- reuses
    app/engines/indicators/rsi.py::rsi() directly, no new calculation.
    30-70 -> healthy ("has momentum, not yet exhausted"), outside that
    -> neutral ("extended, less fresh room"). Deliberately the simple
    2-band version -- no validation data exists yet to justify a more
    elaborate scheme. NEW.

  Velocity (ATR-normalized ROC, "accelerating vs. flat vs.
    decelerating") -- no precedent anywhere in TAOS or Quantora
    (confirmed via search), genuinely new/first-principles. A single
    velocity reading can't be "accelerating" on its own -- computed
    twice (current N-bar window and the N-bar window before that) and
    compared: |velocity_now| < 1.0 ATR -> neutral ("flat");
    |velocity_now| >= |velocity_prior| -> healthy ("accelerating");
    otherwise -> neutral ("decelerating"). N per timeframe: 15m/1h/1d=10,
    1w=6, 1m=4. NEW, unvalidated.

INDEX SCOPE (2026-08-22): every check above except Volume runs
  unchanged against an index -- the technique (S/R rolling extremes,
  ATR-based consolidation/velocity, Wilder ADX/RSI) only needs OHLC,
  which indices have. Volume does NOT transfer: confirmed live that
  Upstox returns a literal 0 for index candle volume on every bar (an
  index is not a traded instrument), so it's replaced with a
  `not_applicable` status -- distinct from `insufficient`, and excluded
  from _overall()'s AND-logic rather than forcing every index timeframe
  to read "insufficient_data" the way a genuine data gap would. Every
  OTHER check's `confidence` is downgraded to "extrapolated" for index
  requests: the TECHNIQUE is unchanged, but none of the numbers
  (S/R cap/cluster tolerance, ADX 25, RSI 30-70, Velocity threshold,
  Consolidation ATR ratios) were ever tuned or validated against index
  price behavior -- all of it was swept against Jaimin's own stock
  charts. Flagged, not silently reused as "proven".
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.engines.indicators.rsi import _wilder_smooth, rsi as wilder_rsi
from app.engines.research.quicklook_chart import get_index_quicklook_chart, get_stock_quicklook_chart

Check = dict[str, Any]

_TIMEFRAMES = ["15m", "1h", "1d", "1w", "1m"]

# ---------------------------------------------------------------------
# S/R proximity -- multi-window rolling extremes + clustering, ported
# from taos/levels_v2.py's _raw_levels/_cluster, parameterized per
# timeframe instead of hardcoded to 1h.
# ---------------------------------------------------------------------

_SR_WINDOWS: dict[str, list[int]] = {
    "15m": [5, 10, 15, 20, 25, 30, 40, 50, 75, 100, 125, 150, 175, 200, 300, 400, 600],
    "1h": [5, 10, 15, 20, 30, 40, 50, 75, 100, 150, 200, 250, 300, 400],
    "1d": [5, 10, 15, 20, 30, 40, 50, 75, 100, 150, 200, 250, 300, 400],
    "1w": [2, 3, 4, 5, 7, 10, 15, 20, 25, 30, 40, 50, 75, 100, 130],
    "1m": [2, 3, 4, 6, 9, 12, 18, 24, 36],
}
_SR_CLUSTER_TOL = {"15m": 0.5, "1h": 1.2, "1d": 1.2, "1w": 2.0, "1m": 3.5}
_SR_CAP = {"15m": 10.0, "1h": 10.0, "1d": 15.0, "1w": 30.0, "1m": 45.0}
_SR_CONFIDENCE = {"15m": "proven", "1h": "proven", "1d": "proven", "1w": "proven", "1m": "extrapolated"}

# ATR-adaptive tolerance (approved fix, 2026-08-22) -- a FLOOR extension
# of the proven flat _SR_CLUSTER_TOL above, not a replacement:
# max(flat, ATR_MULT * atr_pct). Live-checked across 10 mixed-volatility
# stocks (RELIANCE/TCS/INFY/HDFCBANK/TATAMOTORS/ADANIENT/DCAL/SUNPHARMA/
# BAJFINANCE/ITC) before picking these multipliers -- a single universal
# multiplier does NOT reproduce today's proven baseline (the multiplier
# that matches it swings from ~2x ATR at 15m/1h down to ~0.25x ATR at
# 1m, a real pattern: at higher timeframes a full ATR-width is far more
# than "the same level", at 15m normal noise within one ATR usually IS
# the same level retested). Each ATR_MULT below is calibrated so a
# MEDIAN-volatility stock from that sample resolves to exactly today's
# flat value -- zero behavior change for typical stocks, only widening
# for above-median volatility ones (e.g. 1h DCAL: ATR alone is 1.92%,
# already wider than the flat 1.2% tolerance -- today's flat value
# under-serves it). ATR periods reuse the SAME choices Consolidation
# (15m/1h/1d) and Velocity (1w/1m) already established elsewhere in this
# file, not new ones invented for this.
_SR_TOLERANCE_ATR_PERIOD = {"15m": 60, "1h": 50, "1d": 50, "1w": 14, "1m": 14}
_SR_ATR_MULT = {"15m": 2.0, "1h": 2.0, "1d": 0.5, "1w": 0.35, "1m": 0.25}

# Strength-based cap exemption (re-approved 2026-08-23, originally
# approved/built/reverted via the p2 checkpoint before the ATR-adaptive
# tolerance and touch/rejection/breakout work landed on top). A zone
# with n_windows >= this threshold is shown regardless of distance from
# spot -- same principle as TAOS's own mtf.py::KEEP_STARRED_BEYOND_CAP
# (a level confirmed on 2+ timeframes is never dropped for distance
# there); here the strength signal is single-timeframe window-agreement
# count instead of cross-timeframe agreement.
#
# Re-verified against the CURRENT codebase before re-applying, not
# assumed unchanged: live-checked DCAL's 1d zones under the new ATR-
# adaptive tolerance (2.23% vs the old flat 1.2%) and got byte-identical
# zones/n_windows to the original pre-revert analysis -- the tolerance
# change affects CLUSTERING (which raw window-extremes merge into a
# zone), not the CAP (which zones are close enough to spot to print),
# so the two pieces of work don't conflict. 4 is unchanged from the
# original approval: DCAL's 202.47 (n_windows=6, ~207 hand-marked
# resistance) clears it; DCAL's 224.40 (n_windows=2, ~220 hand-marked
# resistance) still does NOT -- flagged then and still true now, not
# fixed by this change (n_windows=2 is genuinely weak by this method's
# own yardstick regardless of tolerance).
#
# Scope: 1d/1w/1m per Jaimin's confirmation that all three should get
# this, not just daily. 15m/1h caps stay flat -- no reason surfaced to
# change them.
_SR_STRENGTH_EXEMPT_THRESHOLD: dict[str, int] = {"1d": 4, "1w": 4, "1m": 4}

# Touch/rejection/breakout history (approved fix, 2026-08-22): a swing
# point (fractal, half-width below) landing within a zone's tolerance
# band counts as a touch -- NOT any candle whose range merely overlaps
# the band. Live-checked: the naive "any overlapping candle" version
# produced 92-161 "touches" per zone on DCAL's 7-year daily history, an
# artifact of the stock drifting through that price over the years, not
# reacting at it; swing-filtering brought that to a believable 1-24.
# Fixed at 3 bars across every timeframe (bar-count-relative, like every
# other window in this file) rather than tuned per timeframe -- simplest
# defensible choice absent evidence a per-timeframe value is needed.
_SR_SWING_WIDTH = 3
# Outcome window, upper end of the Reaction Engine spec's own "next 1-5
# candles" language. Starts AFTER the swing's own _SR_SWING_WIDTH-bar
# confirmation window ends, not overlapping it -- a fractal swing high
# is BY DEFINITION the local max of its own confirmation window, so
# measuring "did it break out" using bars inside that same window is
# circular. (Live-checked: an earlier version of this measured the
# outcome starting immediately after the touch bar, overlapping the
# swing's own confirmation window, and produced 100% rejection / 0%
# breakout even on arbitrary prices with no S/R significance at all --
# the tell that something was circular, not that every price was a
# strong zone.)
_SR_OUTCOME_BARS = 5


def _raw_levels(df: pd.DataFrame, windows: list[int]) -> list[float]:
    highs, lows = df["high"].to_numpy(), df["low"].to_numpy()
    n = len(df)
    levels: list[float] = []
    for w in windows:
        if w > n:
            continue
        levels.append(float(highs[-w:].max()))
        levels.append(float(lows[-w:].min()))
    return levels


def _cluster_levels(levels: list[float], tol_pct: float) -> list[dict]:
    """Different windows landing on nearly the same price are one level
    seen from multiple lookbacks -- ported directly from levels_v2.py's
    own _cluster(); n_windows (how many lookbacks agree) is the evidence
    weight, same there as here."""
    if not levels:
        return []
    ordered = sorted(levels)
    zones: list[dict] = []
    current = [ordered[0]]
    for price in ordered[1:]:
        if abs(price - current[-1]) / current[-1] * 100 <= tol_pct:
            current.append(price)
        else:
            zones.append({"price": sum(current) / len(current), "n_windows": len(current)})
            current = [price]
    zones.append({"price": sum(current) / len(current), "n_windows": len(current)})
    return zones


def _sr_tolerance_pct(df: pd.DataFrame, timeframe: str) -> float:
    """ATR-adaptive cluster/touch tolerance -- see the _SR_ATR_MULT
    constant's own comment for the full provenance. Falls back to the
    flat value when there isn't enough history for the ATR period (same
    honest-degradation convention as every other check in this file) --
    _atr() is defined later in this module (Consolidation section) but
    resolved at call time, same as every other forward reference here."""
    period = _SR_TOLERANCE_ATR_PERIOD[timeframe]
    flat = _SR_CLUSTER_TOL[timeframe]
    if len(df) < period + 1:
        return flat
    atr_now = float(_atr(df, period).iloc[-1])
    spot = float(df["close"].iloc[-1])
    if not atr_now or pd.isna(atr_now) or not spot:
        return flat
    atr_pct = atr_now / spot * 100
    return max(flat, _SR_ATR_MULT[timeframe] * atr_pct)


def _swing_indices(df: pd.DataFrame, width: int) -> tuple[set[int], set[int]]:
    """Fractal swing highs/lows -- bar i's high/low is a swing point if
    it's the max/min of the window [i-width, i+width]. See _SR_SWING_WIDTH's
    comment for why touches are defined off swing points, not raw
    candle-range overlap."""
    highs, lows = df["high"].to_numpy(), df["low"].to_numpy()
    n = len(df)
    swing_high = {i for i in range(width, n - width) if highs[i] == highs[i - width : i + width + 1].max()}
    swing_low = {i for i in range(width, n - width) if lows[i] == lows[i - width : i + width + 1].min()}
    return swing_high, swing_low


# Reaction Classification (Phase 2 continuation, approved 2026-08-23) --
# enriches _sr_touch_history's own per-touch loop with a classified
# `reactions` list, alongside (not replacing) its existing aggregate
# touch_count/rejection_count/breakout_count fields, which stay byte-
# identical to before this change. Not a standalone check: this is
# descriptive detail about zones sr_proximity already owns (which
# already-selected top-3-per-side zones, same tolerance/ATR period),
# not a new independent signal -- no confidence/AND-logic decision
# needed, it inherits sr_proximity's own.
#
# Scope: S/R zones ONLY, not Order Blocks or Liquidity Sweeps -- neither
# of those has an existing per-touch enumeration the way S/R's swing-
# based touch history already does; extending to them would mean
# building new touch-detection first, not reusing proven machinery.
#
# Two new per-touch measurements, both first-principles (confirmed
# nothing existing computes either):
#   wick_ratio -- (far wick) / (candle's own high-low range), 0 if the
#     candle has no range. Resistance touches use the UPPER wick,
#     support touches the LOWER wick -- same side-inference discipline
#     as the rest of this function (which kind of swing touched, not
#     the candle's own close).
#   move_atr -- how far price moved away from (rejection) or beyond
#     (breakout) the zone within the SAME outcome window already used
#     for rejection_count/breakout_count, in units of the SAME
#     per-timeframe ATR period _sr_tolerance_pct already uses
#     (_SR_TOLERANCE_ATR_PERIOD) -- no new ATR period invented.
#
# Category thresholds -- both live-validated against RELIANCE/DCAL
# (1d/1h/1w, ~440 real touches) before finalizing, not assumed:
#   move_atr < 1.0 -> NO_REACTION (carved out of the rejection bucket).
#     1.0 reuses Velocity's own already-established _VELOCITY_FLAT_
#     THRESHOLD rather than inventing a new number. At 0.5 ATR,
#     NO_REACTION was under-represented (8.6% of touches, felt too rare
#     to be a useful bucket); at 1.0 it settled at a believable 16%.
#   wick_ratio >= 0.5 -> STRONG_REJECTION, else WEAK_REJECTION (within
#     the remaining rejection touches). 0.5 -- wick is at least half the
#     candle's own range, the standard "decisive rejection candle"
#     threshold -- validated against the real distribution's p75 (0.51),
#     so it splits roughly the top quartile by decisiveness into STRONG,
#     not an arbitrary cut.
#   Breakout side: "held" is outcome[-1] beyond the SAME hi_band/lo_band
#     boundary already used to define breakout_base -- BREAKOUT/
#     BREAKDOWN if still beyond by the window's last bar, FAILED_
#     BREAKOUT/FAILED_BREAKDOWN if it reversed back inside by then.
#
# Final validated distribution (442 touches): WEAK_REJECTION 52%,
# STRONG_REJECTION 20%, NO_REACTION 16%, BREAKOUT 5%, BREAKDOWN 3%,
# FAILED_BREAKDOWN 2%, FAILED_BREAKOUT 2% -- all 7 categories present,
# majority-but-not-monolithic (most zone tests are unremarkable holds,
# genuine breaks are the minority), matches real market behavior.
#
# Confirmation delay / repaint: identical to the aggregate counts this
# already shares a loop with -- a touch is only ever classified once its
# outcome window fully closes (same `i + end_off > n: continue` skip),
# never partially. NON_REPAINTING once computed.
_REACTION_MOVE_ATR_THRESHOLD = 1.0
_REACTION_WICK_RATIO_THRESHOLD = 0.5


def _sr_touch_history(df: pd.DataFrame, price: float, tol_pct: float, timeframe: str) -> dict:
    """touch_count/rejection_count/breakout_count/recency_bars for one
    zone, over the full fetched history -- see _SR_SWING_WIDTH and
    _SR_OUTCOME_BARS' own comments for why swing-based touches and a
    confirmation-window-clear outcome offset are both load-bearing, not
    stylistic choices. `reactions` is a new, additive per-touch
    classification list -- see this section's own header comment above.

    Side (tested as resistance vs support) comes from which KIND of
    swing touched, not the touch candle's own close -- a genuine
    rejection candle's own close is often already outside the band
    (long-wick rejection shape), which misclassified most real
    rejections in an earlier close-based side-inference attempt."""
    highs, lows, closes = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    opens = df["open"].to_numpy()
    n = len(df)
    swing_high, swing_low = _swing_indices(df, _SR_SWING_WIDTH)
    lo_band, hi_band = price * (1 - tol_pct / 100), price * (1 + tol_pct / 100)
    start_off, end_off = _SR_SWING_WIDTH + 1, _SR_SWING_WIDTH + 1 + _SR_OUTCOME_BARS
    atr_series = _atr(df, _SR_TOLERANCE_ATR_PERIOD[timeframe]).to_numpy()

    touches = rejections = breakouts = 0
    last_touch_i: int | None = None
    reactions: list[dict[str, Any]] = []
    for i in sorted(swing_high | swing_low):
        if i + end_off > n:
            continue
        as_resistance = i in swing_high and lo_band <= highs[i] <= hi_band
        as_support = i in swing_low and lo_band <= lows[i] <= hi_band
        if not (as_resistance or as_support):
            continue
        touches += 1
        last_touch_i = i
        outcome = closes[i + start_off : i + end_off]
        atr_now = atr_series[i]
        atr_ok = bool(atr_now) and not np.isnan(atr_now)
        rng = highs[i] - lows[i]
        # category/move_atr default to the same "nothing decisive
        # happened" fallback used for NO_REACTION -- covers the
        # razor-edge float-equality case where a close lands exactly ON
        # hi_band/lo_band, satisfying neither the strict rejection-all
        # nor the strict breakout-any condition below (pre-existing in
        # the original rejection/breakout counters too: that case
        # already incremented neither counter, just now also needs a
        # defined reaction record rather than reusing a stale one).
        category, move_atr = "NO_REACTION", 0.0
        if as_resistance:
            wick_ratio = ((highs[i] - max(opens[i], closes[i])) / rng) if rng else 0.0
            if (outcome < hi_band).all():
                rejections += 1
                move_atr = ((price - outcome.min()) / atr_now) if atr_ok else 0.0
                category = (
                    "NO_REACTION"
                    if move_atr < _REACTION_MOVE_ATR_THRESHOLD
                    else ("STRONG_REJECTION" if wick_ratio >= _REACTION_WICK_RATIO_THRESHOLD else "WEAK_REJECTION")
                )
            elif (outcome > hi_band).any():
                breakouts += 1
                move_atr = ((outcome.max() - price) / atr_now) if atr_ok else 0.0
                category = "BREAKOUT" if outcome[-1] > hi_band else "FAILED_BREAKOUT"
        else:
            wick_ratio = ((min(opens[i], closes[i]) - lows[i]) / rng) if rng else 0.0
            if (outcome > lo_band).all():
                rejections += 1
                move_atr = ((outcome.max() - price) / atr_now) if atr_ok else 0.0
                category = (
                    "NO_REACTION"
                    if move_atr < _REACTION_MOVE_ATR_THRESHOLD
                    else ("STRONG_REJECTION" if wick_ratio >= _REACTION_WICK_RATIO_THRESHOLD else "WEAK_REJECTION")
                )
            elif (outcome < lo_band).any():
                breakouts += 1
                move_atr = ((price - outcome.min()) / atr_now) if atr_ok else 0.0
                category = "BREAKDOWN" if outcome[-1] < lo_band else "FAILED_BREAKDOWN"
        reactions.append({
            "bar_recency": n - 1 - i,
            "category": category,
            "wick_ratio": round(float(wick_ratio), 3),
            "move_atr": round(float(move_atr), 3),
        })
    recency_bars = (n - 1 - last_touch_i) if last_touch_i is not None else None
    return {
        "touch_count": touches,
        "rejection_count": rejections,
        "breakout_count": breakouts,
        "recency_bars": recency_bars,
        "reactions": reactions,
    }


def _check_sr_proximity(df: pd.DataFrame, timeframe: str) -> Check:
    confidence = _SR_CONFIDENCE[timeframe]
    if len(df) < 5:
        return {"status": "insufficient", "detail": "not enough bars to derive S/R levels", "confidence": confidence}
    spot = float(df["close"].iloc[-1])
    windows = [w for w in _SR_WINDOWS[timeframe] if w <= len(df)]
    if not windows:
        return {"status": "insufficient", "detail": "not enough history for any configured window", "confidence": confidence}
    tol_pct = _sr_tolerance_pct(df, timeframe)
    zones = _cluster_levels(_raw_levels(df, windows), tol_pct)
    cap = _SR_CAP[timeframe]
    exempt_threshold = _SR_STRENGTH_EXEMPT_THRESHOLD.get(timeframe)
    nearby = [
        z
        for z in zones
        if abs(z["price"] - spot) / spot * 100 <= cap
        or (exempt_threshold is not None and z["n_windows"] >= exempt_threshold)
    ]
    if not nearby:
        return {
            "status": "neutral",
            "detail": f"no clustered S/R zone within {cap:.0f}% of spot",
            "confidence": confidence,
            "tolerance_pct": round(tol_pct, 3),
            "nearest_zone": None,
            "nearest_support": None,
            "nearest_resistance": None,
            "nearest_support_stats": None,
            "nearest_resistance_stats": None,
            "support_levels": [],
            "resistance_levels": [],
        }
    nearest = min(nearby, key=lambda z: abs(z["price"] - spot))
    distance_pct = abs(nearest["price"] - spot) / spot * 100
    # Support = nearest zone BELOW spot, resistance = nearest zone ABOVE --
    # split out from the single "nearest either side" figure above
    # specifically for the Buy/Sell-level UI (approved mockup, 2026-08-22):
    # "Buy near support, Sell near resistance" needs both sides, not just
    # whichever is closer overall. Same underlying zones, just partitioned
    # by which side of spot they sit on.
    supports = sorted((z for z in nearby if z["price"] < spot), key=lambda z: spot - z["price"])
    resistances = sorted((z for z in nearby if z["price"] > spot), key=lambda z: z["price"] - spot)
    nearest_support = supports[0]["price"] if supports else None
    nearest_resistance = resistances[0]["price"] if resistances else None
    # Full chart overlay (approved fix, 2026-08-22): live-checked across
    # RELIANCE/TCS/INFY x all 5 timeframes -- typically 3-10 clustered
    # zones fall within the cap per side, most of it single-window noise
    # (n_windows=1). Ranked by n_windows (the same confluence-strength
    # signal levels_v2.py already surfaces) and capped to the top 3 per
    # side -- strongest, most genuinely-agreed-upon zones only, so the
    # chart doesn't turn into a wall of dashed lines.
    _SR_CHART_CAP_PER_SIDE = 3
    # confluent defaults False here -- _mark_confluence() (called once from
    # analyze_trend(), after all 5 timeframes exist) flips it True where a
    # cross-timeframe match is found. Kept as a real field on every level
    # (not omitted when False) so the frontend never has to special-case
    # its absence. touch_count/rejection_count/breakout_count/recency_bars
    # (approved fix, 2026-08-22) come from _sr_touch_history() -- an
    # independent evidence layer from real historical price reaction, not
    # a restatement of n_windows (which only measures how many different
    # LOOKBACK LENGTHS agree on this price). Computed only for these
    # already-selected top-3-per-side zones, not every raw cluster --
    # bounded, live-tested at ~0.1-1s including fetch, no need to run it
    # against zones that never make it into the response anyway.
    support_levels = [
        {"price": round(z["price"], 2), "n_windows": z["n_windows"], "confluent": False, **_sr_touch_history(df, z["price"], tol_pct, timeframe)}
        for z in sorted(supports, key=lambda z: -z["n_windows"])[:_SR_CHART_CAP_PER_SIDE]
    ]
    resistance_levels = [
        {"price": round(z["price"], 2), "n_windows": z["n_windows"], "confluent": False, **_sr_touch_history(df, z["price"], tol_pct, timeframe)}
        for z in sorted(resistances, key=lambda z: -z["n_windows"])[:_SR_CHART_CAP_PER_SIDE]
    ]
    # "Close" to a level, not merely within the printable cap -- three
    # cluster-widths is this check's own definition of proximity, since
    # levels_v2.py itself only defines a cap (what's worth printing at
    # all), not a separate "near" threshold.
    ideal_max = tol_pct * 3
    status = "healthy" if distance_pct <= ideal_max and nearest["n_windows"] >= 3 else "neutral"
    # nearest_support/nearest_resistance are ranked by DISTANCE, while
    # support_levels/resistance_levels are ranked by STRENGTH (n_windows)
    # -- the nearest-by-distance zone isn't guaranteed to be one of the
    # top-3-by-strength zones that already got touch-history computed
    # above, so the Buy/Sell-level UI needs its own pair computed here
    # rather than trying to find a match that might not exist (approved
    # fix, 2026-08-23).
    nearest_support_stats = _sr_touch_history(df, nearest_support, tol_pct, timeframe) if nearest_support is not None else None
    nearest_resistance_stats = _sr_touch_history(df, nearest_resistance, tol_pct, timeframe) if nearest_resistance is not None else None
    return {
        "status": status,
        "detail": f"nearest S/R zone {nearest['price']:.2f} ({nearest['n_windows']} windows agree), {distance_pct:.2f}% away",
        "confidence": confidence,
        "tolerance_pct": round(tol_pct, 3),
        "nearest_zone": round(nearest["price"], 2),
        "nearest_support": round(nearest_support, 2) if nearest_support is not None else None,
        "nearest_resistance": round(nearest_resistance, 2) if nearest_resistance is not None else None,
        "nearest_support_stats": nearest_support_stats,
        "nearest_resistance_stats": nearest_resistance_stats,
        "support_levels": support_levels,
        "resistance_levels": resistance_levels,
        "distance_pct": round(distance_pct, 3),
        "n_windows": nearest["n_windows"],
    }


# ---------------------------------------------------------------------
# Cross-timeframe S/R confluence (approved fix, 2026-08-22): a level on
# 15m/1h/1d gets flagged "confluent" if it sits within a HIGHER
# timeframe's own cluster tolerance of that higher timeframe's SINGLE
# strongest zone per side (support_levels[0]/resistance_levels[0] -- the
# same n_windows-ranked ordering support_levels/resistance_levels are
# already sorted by, just the strongest one rather than all 3 chart-
# drawn candidates). Live-checked across 12 symbols before settling on
# this: matching against all 3 drawn zones per higher timeframe made
# confluence trivially true 93% of the time (up to 4 higher timeframes x
# 3 candidates x each timeframe's own generous tolerance covers most of
# the price axis) -- worthless as a "special" signal. Restricting to the
# single strongest zone per side brings the hit rate down to a
# believable ~50%/25%/20% for 15m/1h/1d respectively (naturally lower
# for coarser timeframes, which have fewer higher timeframes left to
# check against), while still meaningfully discriminating within one
# symbol (not all-or-nothing). Reuses _SR_CLUSTER_TOL (each timeframe's
# own "same zone" definition) rather than inventing a new cross-TF
# threshold. Matched against the union of the higher timeframe's
# support+resistance, not restricted to matching side -- a physical S/R
# zone doesn't stop being the same zone just because a coarser
# timeframe's clustering currently classifies it on the other side of
# spot. Only 15m/1h/1d are checked (1w/1m are reference-only sources
# here, never a highlighted target -- Monthly is this system's ceiling,
# and Weekly was scoped out explicitly even though 1m technically sits
# above it too).
# ---------------------------------------------------------------------

_CONFLUENCE_HIGHER_TFS: dict[str, list[str]] = {
    "15m": ["1h", "1d", "1w", "1m"],
    "1h": ["1d", "1w", "1m"],
    "1d": ["1w", "1m"],
}


def _mark_confluence(timeframes: dict[str, dict]) -> None:
    """Mutates support_levels/resistance_levels' `confluent` flags in
    place -- called once from analyze_trend() after all 5 timeframes'
    checks exist, since matching needs every timeframe's levels at once."""
    for tf, higher_tfs in _CONFLUENCE_HIGHER_TFS.items():
        sr = timeframes[tf]["sr_proximity"]
        own_levels = sr.get("support_levels", []) + sr.get("resistance_levels", [])
        if not own_levels:
            continue
        for higher_tf in higher_tfs:
            higher_sr = timeframes[higher_tf]["sr_proximity"]
            strongest = [
                z["price"]
                for z in (higher_sr.get("support_levels") or [])[:1] + (higher_sr.get("resistance_levels") or [])[:1]
            ]
            if not strongest:
                continue
            # Reads the higher timeframe's own ACTUAL dynamic tolerance
            # (approved fix, 2026-08-22) -- ATR-adaptive now, not the flat
            # constant -- falls back to the flat value only if tolerance_pct
            # is somehow absent (e.g. a future insufficient-data branch).
            tol = higher_sr.get("tolerance_pct", _SR_CLUSTER_TOL[higher_tf])
            for level in own_levels:
                if level["confluent"]:
                    continue
                if any(abs(level["price"] - hp) / hp * 100 <= tol for hp in strongest):
                    level["confluent"] = True


# ---------------------------------------------------------------------
# Market Structure -- HH/HL/LH/LL sequencing + BOS/CHoCH (Phase 2,
# approved 2026-08-23). Classical structure, not ICT's "Advanced"
# STH/ITH/LTH hierarchy -- that scheme is too subjective/non-
# deterministic for this project's no-vague-definitions rule. Reuses
# _swing_indices()/_SR_SWING_WIDTH from the S/R touch-history engine
# directly, same fractal definition, not a second one.
#
# A wick-only breach without a CLOSE beyond the level is deliberately
# NOT treated as BOS/CHoCH here -- that's a liquidity sweep/grab, a
# separate, later concept this check does not conflate with structure.
#
# Live-checked before finalizing (prototyped against RELIANCE/DCAL,
# 1d/1w) -- two real bugs found and fixed during that check, not
# assumed away:
#   1. Raw fractal swings are NOT naturally alternating -- 48 cases on
#      RELIANCE 1d alone of two same-type swings back-to-back with no
#      opposite-type swing between them. _ms_alternating_swings() below
#      merges consecutive same-type runs to the single most extreme
#      point before any HH/HL/LH/LL logic runs.
#   2. A naive "check every bar's close against the reference" fired
#      the same BOS/CHoCH repeatedly for every bar price stayed beyond
#      the reference (202 "events" on RELIANCE 1d, mostly the same
#      crossing re-detected 5 bars running) -- fixed with proper edge-
#      triggering (only the bar where a close first crosses, re-armed
#      whenever the reference itself updates), bringing counts down to
#      a believable 6-45 per symbol/timeframe.
#
# EXCLUDED from _overall()'s AND-logic (see _analyze_timeframe) -- its
# status vocabulary (bullish/bearish/transitional) is directional
# context, not a pass/fail favorability gate like the other 6 checks;
# folding it in would make "ready" impossible for any symbol, since
# none of these values ever equal "healthy".
#
# confidence is always "new", including for index scope -- deliberately
# NOT put through _downgrade_confidence(). That downgrade exists because
# other checks' NUMERIC THRESHOLDS were tuned/validated against stock
# price behavior specifically; this check has no such threshold (width=3
# is a fixed structural parameter, not a calibrated number), so there is
# nothing stock-specific to "extrapolate" from when applied to an index.
# ---------------------------------------------------------------------


def _ms_alternating_swings(df: pd.DataFrame) -> list[tuple[int, str, float]]:
    """Chronological (bar_idx, 'H'|'L', price) list, guaranteed to
    alternate type -- collapses consecutive same-type raw fractal swings
    down to the single most extreme one (highest of consecutive highs,
    lowest of consecutive lows). See this section's own header comment
    for why this step is load-bearing, not defensive extra code."""
    swing_high, swing_low = _swing_indices(df, _SR_SWING_WIDTH)
    highs, lows = df["high"].to_numpy(), df["low"].to_numpy()
    raw = sorted([(i, "H", float(highs[i])) for i in swing_high] + [(i, "L", float(lows[i])) for i in swing_low])
    if not raw:
        return []
    merged: list[tuple[int, str, float]] = []
    i = 0
    while i < len(raw):
        j = i
        best = raw[i]
        while j + 1 < len(raw) and raw[j + 1][1] == raw[i][1]:
            j += 1
            candidate = raw[j]
            if (candidate[1] == "H" and candidate[2] > best[2]) or (candidate[1] == "L" and candidate[2] < best[2]):
                best = candidate
        merged.append(best)
        i = j + 1
    return merged


def _ms_walk(df: pd.DataFrame) -> dict[str, Any]:
    """Shared walk-forward: confirmed swings -> structure label over time
    -> EVERY BOS/CHoCH event (not just the latest). Extracted (2026-08-23)
    so Order Blocks can anchor off the full event history without
    duplicating this logic -- _check_market_structure() only ever needed
    the latest event, Order Blocks needs all of them. Behavior is
    unchanged from the original single-function version; see this
    section's header comment for the two live-checked bugs this walk
    already accounts for (non-alternating raw swings, and naive
    same-bar-repeated event firing)."""
    closes = df["close"].to_numpy()
    n = len(closes)
    merged = _ms_alternating_swings(df)
    # Each swing at raw index i is only KNOWN starting at bar i+width --
    # confirms_at maps "the bar this swing becomes visible" to what
    # confirms there, so the walk below never uses a swing before it
    # could actually have been known (Section 25 no-lookahead).
    confirms_at: dict[int, list[tuple[str, float, int]]] = {}
    for idx, typ, price in merged:
        confirms_at.setdefault(idx + _SR_SWING_WIDTH, []).append((typ, price, idx))

    last_h_price: float | None = None
    last_l_price: float | None = None
    latest_h: tuple[float, int] | None = None
    latest_l: tuple[float, int] | None = None
    last_two_labels: list[str] = []
    structure = "insufficient"
    events: list[dict[str, Any]] = []
    was_beyond_h = was_beyond_l = False

    for bar in range(n):
        for typ, price, idx in confirms_at.get(bar, []):
            label = None
            if typ == "H":
                if last_h_price is not None:
                    # Strict > -- an exact tie defaults to LH, not HH:
                    # don't claim a fresh higher-high on a tie.
                    label = "HH" if price > last_h_price else "LH"
                last_h_price = price
                latest_h = (price, idx)
                was_beyond_h = False  # new reference -- re-arm the edge trigger
            else:
                if last_l_price is not None:
                    label = "HL" if price > last_l_price else "LL"
                last_l_price = price
                latest_l = (price, idx)
                was_beyond_l = False
            if label is not None:
                last_two_labels.append(label)
                last_two_labels = last_two_labels[-2:]
                if len(last_two_labels) == 2:
                    pair = (last_two_labels[0], last_two_labels[1])
                    if pair == ("HH", "HL"):
                        structure = "bullish"
                    elif pair == ("LH", "LL"):
                        structure = "bearish"
                    else:
                        structure = "transitional"

        # BOS/CHoCH only evaluated once structure is defined -- no
        # baseline to "change character" from while transitional/
        # insufficient (see module note above).
        if structure in ("bullish", "bearish") and latest_h is not None and latest_l is not None:
            c = closes[bar]
            beyond_h = c > latest_h[0]
            beyond_l = c < latest_l[0]
            if beyond_h and not was_beyond_h:
                events.append({
                    "type": "bos" if structure == "bullish" else "choch",
                    "side": "high",
                    "direction": "up",
                    "ref_price": round(latest_h[0], 2),
                    "bar": bar,
                })
            if beyond_l and not was_beyond_l:
                events.append({
                    "type": "bos" if structure == "bearish" else "choch",
                    "side": "low",
                    "direction": "down",
                    "ref_price": round(latest_l[0], 2),
                    "bar": bar,
                })
            was_beyond_h, was_beyond_l = beyond_h, beyond_l

    return {
        "structure": structure,
        "latest_swing_high": latest_h,
        "latest_swing_low": latest_l,
        "events": events,
        "n_bars": n,
    }


def _check_market_structure(df: pd.DataFrame, timeframe: str) -> Check:
    confidence = "new"
    if len(df) < _SR_SWING_WIDTH * 2 + 1:
        return {"status": "insufficient", "detail": "not enough bars to detect any swings", "confidence": confidence}

    walk = _ms_walk(df)
    structure = walk["structure"]
    n = walk["n_bars"]

    if structure == "insufficient":
        return {
            "status": "insufficient",
            "detail": "not enough confirmed swings to classify structure yet",
            "confidence": confidence,
        }

    latest_h, latest_l = walk["latest_swing_high"], walk["latest_swing_low"]
    latest_swing_high = {"price": round(latest_h[0], 2), "recency_bars": n - 1 - latest_h[1]} if latest_h else None
    latest_swing_low = {"price": round(latest_l[0], 2), "recency_bars": n - 1 - latest_l[1]} if latest_l else None

    events = walk["events"]
    if events:
        latest_event = events[-1]
        event_recency = n - 1 - latest_event["bar"]
        event_label = "BOS" if latest_event["type"] == "bos" else "CHoCH"
        detail = (
            f"{structure.capitalize()} structure -- {event_label} vs {latest_event['side']} "
            f"{latest_event['ref_price']:.2f}, {event_recency} bar(s) ago"
        )
        latest_event_out = {
            "type": latest_event["type"],
            "side": latest_event["side"],
            "ref_price": latest_event["ref_price"],
            "recency_bars": event_recency,
        }
    else:
        detail = f"{structure.capitalize()} structure -- no BOS/CHoCH yet against current swings"
        latest_event_out = None

    return {
        "status": structure,
        "detail": detail,
        "confidence": confidence,
        "latest_swing_high": latest_swing_high,
        "latest_swing_low": latest_swing_low,
        "latest_event": latest_event_out,
    }


# ---------------------------------------------------------------------
# Order Blocks + Imbalance (Phase 2 continuation, approved 2026-08-23).
# Source of truth: Jaimin's own trading notes (PDF), not general SMC/ICT
# internet consensus. "Imbalance" is his term for the standard 3-candle
# gap (same math as a Fair Value Gap) -- never called "FVG" anywhere in
# this code, by instruction.
#
# OB = the last opposite-color candle immediately preceding an impulsive
# move that CAUSES a BOS or CHoCH (both count -- a CHoCH is just as much
# an impulsive break as a BOS, differing only in structural label, not
# mechanism). Refined to the single most extreme wick within any
# consecutive run of that same opposite color. Validity is automatic by
# construction: an OB is only ever generated from an ALREADY-CONFIRMED
# break event (via _ms_walk's events list) -- there is no path that
# creates one from a candle that merely "looks like" a reversal without
# a real break following it, so no separate invalid-flag is needed.
#
# Live-checked before finalizing (RELIANCE/DCAL/TCS/INFY, 1d+1w, 248
# total OB instances) -- found the same over-permissive-confluence
# failure class as the earlier S/R cross-timeframe work: "does this OB
# have ANY same-direction imbalance within N bars" hit 88%+ at N=5,
# barely discriminating (an impulsive move strong enough to cause a
# break is almost definitionally likely to leave some gap somewhere in
# its first few bars). Window=0 (imbalance's first candle must be the OB
# candle itself -- the most literal reading of "sitting adjacent to it")
# keeps it genuinely selective at ~40%.
#
# Zone stores high/low AND midpoint -- Jaimin's own notes say "either
# the base or the 50% mark", deliberately not picked yet; that decision
# waits for actual entry-logic work.
#
# Selection: top 3 most recent per direction, by RECENCY ONLY (approved
# explicitly) -- imbalance-confluence is informational context on each
# OB, never used to override which ones get selected. Matches this
# project's no-composite-score discipline: two independent signals shown
# side by side, not blended into one ranking score.
#
# EXCLUDED from _overall()'s AND-logic, same reasoning as Market
# Structure: adding a 7th mandatory AND-gate would make "ready" harder
# to reach for every existing symbol as an unrequested side effect of
# adding a new, still-unvalidated check. Surfaced as an independent
# evidence layer instead.
#
# confidence is always "new" (never downgraded for index scope) -- same
# reasoning as Market Structure: no stock-tuned numeric threshold exists
# here to extrapolate from (window=0 and the fractal width are both
# fixed structural parameters, not calibrated numbers).
#
# Repaint classification:
#   OB identification (raw + refined): NON_REPAINTING. Entirely
#     contingent on its anchoring BOS/CHoCH, itself non-repainting once
#     the reference swing confirms (Market Structure section). No
#     "provisional OB" state exists -- an OB is never created before its
#     anchoring event has already fired using only already-confirmed
#     information, so there is nothing to retroactively revise.
#   Imbalance detection: NON_REPAINTING. Pure 3-candle geometry -- the
#     moment candle 3 closes, the gap either exists or it doesn't,
#     permanently.
#   Imbalance fill-state: NON_REPAINTING. Monotonic (once filled, never
#     un-filled) and recomputed fresh from confirmed bars each call --
#     never revises a past determination, only advances as genuinely new
#     bars arrive.
# ---------------------------------------------------------------------

_OB_PER_SIDE = 3
_OB_IMBALANCE_WINDOW = 0


def _ob_find_candidate(df: pd.DataFrame, event_bar: int, direction: str) -> dict[str, Any] | None:
    """Walk backward from event_bar-1 to the last opposite-color candle,
    then refine to the most extreme wick within the consecutive run of
    that color -- "the wick that takes over the previous candle's wick,
    closest to the impulsive move." Only ever looks at bars strictly
    before an already-confirmed event -- see the section header for why
    this is NON_REPAINTING."""
    opens, closes = df["open"].to_numpy(), df["close"].to_numpy()
    highs, lows = df["high"].to_numpy(), df["low"].to_numpy()
    want_bearish = direction == "up"  # bullish move -> OB is the last BEARISH candle
    i = event_bar - 1
    while i >= 0:
        is_bearish = closes[i] < opens[i]
        if is_bearish == want_bearish:
            break
        i -= 1
    if i < 0:
        return None
    j, best = i, i
    while j >= 0:
        is_bearish = closes[j] < opens[j]
        if is_bearish != want_bearish:
            break
        if want_bearish:
            if lows[j] < lows[best]:
                best = j
        else:
            if highs[j] > highs[best]:
                best = j
        j -= 1
    return {"idx": best, "high": float(highs[best]), "low": float(lows[best])}


def _ob_find_imbalance(df: pd.DataFrame, ob_idx: int, direction: str) -> dict[str, Any] | None:
    """Standard 3-candle gap starting exactly at the OB candle (window=0
    -- see section header for why this specific tolerance, empirically
    chosen, not the default)."""
    highs, lows = df["high"].to_numpy(), df["low"].to_numpy()
    n = len(df)
    c1, c3 = ob_idx + _OB_IMBALANCE_WINDOW, ob_idx + _OB_IMBALANCE_WINDOW + 2
    if c3 >= n:
        return None
    if direction == "up" and highs[c1] < lows[c3]:
        return {"zone_low": float(highs[c1]), "zone_high": float(lows[c3]), "c1": c1}
    if direction == "down" and lows[c1] > highs[c3]:
        return {"zone_low": float(highs[c3]), "zone_high": float(lows[c1]), "c1": c1}
    return None


def _ob_fill_status(df: pd.DataFrame, imbalance: dict[str, Any], since_bar: int) -> dict[str, Any]:
    lows, highs = df["low"].to_numpy(), df["high"].to_numpy()
    n = len(df)
    for k in range(since_bar, n):
        if lows[k] <= imbalance["zone_high"] and highs[k] >= imbalance["zone_low"]:
            return {"filled": True, "filled_recency_bars": n - 1 - k}
    return {"filled": False, "filled_recency_bars": None}


def _ob_lifecycle(
    df: pd.DataFrame,
    *,
    direction: str,
    source_event_bar: int,
    low: float,
    high: float,
) -> dict[str, Any]:
    """Closed-candle lifecycle after the structure event creates the OB."""
    closes = df["close"].to_numpy()
    lows = df["low"].to_numpy()
    highs = df["high"].to_numpy()
    invalidated_bar: int | None = None
    retest_bars: list[int] = []
    for bar in range(source_event_bar + 1, len(df)):
        invalidated = closes[bar] < low if direction == "up" else closes[bar] > high
        if invalidated:
            invalidated_bar = bar
            break
        if lows[bar] <= high and highs[bar] >= low:
            retest_bars.append(bar)

    lifecycle = "INVALIDATED" if invalidated_bar is not None else "RETESTED" if retest_bars else "FRESH"
    timestamp = lambda bar: pd.Timestamp(df["date"].iloc[bar]).isoformat() if bar is not None else None
    return {
        "lifecycle": lifecycle,
        "retest_count": len(retest_bars),
        "first_retest_at": timestamp(retest_bars[0]) if retest_bars else None,
        "last_retest_at": timestamp(retest_bars[-1]) if retest_bars else None,
        "invalidated_at": timestamp(invalidated_bar),
    }


def _check_order_blocks(df: pd.DataFrame, timeframe: str) -> Check:
    confidence = "new"
    if len(df) < _SR_SWING_WIDTH * 2 + 1:
        return {"status": "insufficient", "detail": "not enough bars to detect any swings", "confidence": confidence}

    walk = _ms_walk(df)
    n = walk["n_bars"]
    events = walk["events"]
    if walk["structure"] == "insufficient" or not events:
        return {
            "status": "insufficient",
            "detail": "not enough confirmed structure/BOS history to anchor an order block yet",
            "confidence": confidence,
            "bullish_obs": [],
            "bearish_obs": [],
        }
    pd_range = _pd_midpoint(walk)

    bullish_obs: list[dict[str, Any]] = []
    bearish_obs: list[dict[str, Any]] = []
    # Most recent first -- top-3 selection is a straight recency cutoff
    # (approved: recency-only, imbalance-confluence stays informational).
    for ev in reversed(events):
        if len(bullish_obs) >= _OB_PER_SIDE and len(bearish_obs) >= _OB_PER_SIDE:
            break
        target = bullish_obs if ev["direction"] == "up" else bearish_obs
        if len(target) >= _OB_PER_SIDE:
            continue
        ob = _ob_find_candidate(df, ev["bar"], ev["direction"])
        if ob is None:
            continue
        imbalance = _ob_find_imbalance(df, ob["idx"], ev["direction"])
        imbalance_out = None
        if imbalance is not None:
            fill = _ob_fill_status(df, imbalance, imbalance["c1"] + 3)
            imbalance_out = {
                "zone_low": round(imbalance["zone_low"], 2),
                "zone_high": round(imbalance["zone_high"], 2),
                **fill,
            }
        ob_midpoint = (ob["high"] + ob["low"]) / 2
        lifecycle = _ob_lifecycle(
            df,
            direction=ev["direction"],
            source_event_bar=ev["bar"],
            low=ob["low"],
            high=ob["high"],
        )
        target.append({
            "direction": "bullish" if ev["direction"] == "up" else "bearish",
            "timeframe": timeframe,
            "high": round(ob["high"], 2),
            "low": round(ob["low"], 2),
            "midpoint": round(ob_midpoint, 2),
            # Premium/Discount (2026-08-23): which half of the CURRENT
            # active range this OB's own midpoint sits in -- reuses the
            # same walk already computed above, no second _ms_walk()
            # call. None only if the range itself isn't available (no
            # confirmed swing on one side yet).
            "premium_discount": (("premium" if ob_midpoint > pd_range[2] else "discount") if pd_range is not None else None),
            "recency_bars": n - 1 - ob["idx"],
            "origin_at": pd.Timestamp(df["date"].iloc[ob["idx"]]).isoformat(),
            "source_event": {
                "type": ev["type"],
                "ref_price": ev["ref_price"],
                "recency_bars": n - 1 - ev["bar"],
                "confirmed_at": pd.Timestamp(df["date"].iloc[ev["bar"]]).isoformat(),
            },
            **lifecycle,
            "imbalance": imbalance_out,
        })

    total = len(bullish_obs) + len(bearish_obs)
    detail = (
        f"{len(bullish_obs)} bullish / {len(bearish_obs)} bearish order block(s) from recent BOS/CHoCH history"
        if total
        else "no valid order blocks found in recent structure history"
    )
    return {
        "status": "healthy" if total > 0 else "neutral",
        "detail": detail,
        "confidence": confidence,
        "bullish_obs": bullish_obs,
        "bearish_obs": bearish_obs,
    }


# ---------------------------------------------------------------------
# Premium/Discount (Phase 2 continuation, approved 2026-08-23). Where
# current price sits within the ACTIVE structural range -- reuses Market
# Structure's own latest_swing_high/latest_swing_low directly, no new
# range concept invented. Live-checked before finalizing (RELIANCE/DCAL,
# 15m/1h/1d/1w/1m): both swings are available even when `structure`
# itself is "transitional" (not just clean bullish/bearish), so this
# check is deliberately NOT gated on structure resolving cleanly -- "what
# range is price in" and "does it form a clean HH/HL sequence" are
# different questions, and gating the simpler one on the harder one
# would needlessly throw away availability. No Equilibrium third state
# (a small band around the exact 50% line some ICT sources use) -- a
# real, recognized term, deliberately skipped for now per explicit
# approval: real (float) prices essentially never land exactly on the
# midpoint, and this can be added later as a small backward-compatible
# change if it turns out to matter.
#
# EXCLUDED from _overall()'s AND-logic, same reasoning as Market
# Structure/Order Blocks: "premium"/"discount" is directional/
# contextual, not a pass/fail favorability gate.
#
# confidence is always "new", never downgraded for index scope -- same
# reasoning as Market Structure/Order Blocks: midpoint arithmetic has no
# stock-tuned number in it to extrapolate from.
#
# Repaint: NON_REPAINTING, entirely contingent on the already-non-
# repainting range (Market Structure section). A live snapshot computed
# fresh from current spot vs. the current range each call, not a
# backtestable per-bar signal -- if ever reused for backtesting, "the
# active range as of time T" would need recomputing from only swings
# confirmed by T, not today's latest range (flagged for then, not a
# concern for this live-snapshot feature).
# ---------------------------------------------------------------------


def _pd_midpoint(walk: dict[str, Any]) -> tuple[float, float, float] | None:
    """(range_low, range_high, midpoint) from Market Structure's own
    latest_swing_high/latest_swing_low -- None if either swing is
    missing. Shared by _check_order_blocks() (per-OB annotation) and
    _check_premium_discount() (standalone status) so both read the exact
    same range, never two independently-derived ones."""
    lh, ll = walk.get("latest_swing_high"), walk.get("latest_swing_low")
    if lh is None or ll is None:
        return None
    range_low, range_high = ll[0], lh[0]
    return range_low, range_high, (range_low + range_high) / 2


def _check_premium_discount(df: pd.DataFrame, timeframe: str) -> Check:
    confidence = "new"
    if len(df) < _SR_SWING_WIDTH * 2 + 1:
        return {"status": "insufficient", "detail": "not enough bars to detect any swings", "confidence": confidence}

    spot = float(df["close"].iloc[-1])
    walk = _ms_walk(df)
    rng = _pd_midpoint(walk)
    if rng is None:
        return {
            "status": "insufficient",
            "detail": "not enough confirmed swings to establish a range yet",
            "confidence": confidence,
        }
    range_low, range_high, midpoint = rng
    status = "premium" if spot > midpoint else "discount"
    distance_pct = abs(spot - midpoint) / midpoint * 100 if midpoint else 0.0
    detail = (
        f"{status.capitalize()} -- {distance_pct:.2f}% {'above' if status == 'premium' else 'below'} "
        f"range midpoint {midpoint:.2f} [{range_low:.2f}, {range_high:.2f}]"
    )
    return {
        "status": status,
        "detail": detail,
        "confidence": confidence,
        "range_low": round(range_low, 2),
        "range_high": round(range_high, 2),
        "midpoint": round(midpoint, 2),
        "distance_from_midpoint_pct": round(distance_pct, 3),
    }


# ---------------------------------------------------------------------
# Liquidity Sweeps / Equal Highs-Lows (Phase 2 continuation, approved
# 2026-08-23). A sweep = a wick-only breach beyond a swing high/low (or
# an "equal" pool of two swings at nearly the same price) that then
# REVERSES, without a close beyond the level -- distinct from BOS/CHoCH,
# which requires a close beyond. Reuses the same fractal/alternating
# swings Market Structure already produces, not a second swing concept.
#
# Equal-highs/lows tolerance: reuses _sr_tolerance_pct() directly (the
# same ATR-adaptive band that already defines "same S/R zone" elsewhere
# in this file) -- a newly-confirmed swing is flagged is_equal_pool when
# it lands within that tolerance of the immediately preceding same-type
# swing. Not a gate on detection -- a single, un-pooled swing is still a
# valid sweep target on its own (real resting liquidity doesn't require
# 2+ touches), just not flagged "equal".
#
# Sweep candidate (exact close condition, per project's no-vague-
# definitions rule): evaluated only once a swing's own confirmation
# window has passed (bar > swing_idx + _SR_SWING_WIDTH, same offset
# discipline as the S/R touch-history outcome window):
#   high-side: high[i] > ref_price AND close[i] <= ref_price
#   low-side:  low[i]  < ref_price AND close[i] >= ref_price
# Mutually exclusive with BOS/CHoCH's own close[i] > ref_price (< for
# lows) by construction -- no double-counting/special-casing needed.
#
# Confirmation delay (Section 26 -- a sweep BY DEFINITION can't be known
# at the moment of the wick, only once the reversal is visible): a
# candidate at bar i is only reported once, within the next
# _SR_OUTCOME_BARS closed bars, a close moves decisively past the
# OPPOSITE side of the breach candle itself (close[k] < low[i] for a
# high-side candidate). Reuses _SR_OUTCOME_BARS -- the project's own
# established "next 1-5 candles" reaction window from the S/R engine --
# rather than inventing a second one. If no such close appears, nothing
# is reported; the reference stays live and can be poked again later
# (unlike BOS/CHoCH, a level can be legitimately re-tested multiple
# times before it eventually breaks or structure moves on).
# NON_REPAINTING, with an explicit multi-bar confirmation delay: the
# event doesn't exist until its confirm bar closes, and is never
# revised afterward.
#
# Retirement: a level stops being sweep-eligible via an INDEPENDENT
# close-beyond check computed directly in the walk below, NOT by reading
# _ms_walk()'s own BOS/CHoCH events -- those are gated on structure
# already being classified bullish/bearish (see _ms_walk's own comment),
# so a genuine close-beyond during a "transitional" stretch wouldn't
# fire there. A level must stop being sweep-eligible the moment price
# closes beyond it, independent of whether Market Structure's own label
# has caught up.
#
# Live-checked before finalizing (RELIANCE/DCAL, all 5 timeframes) --
# believable counts, same order of magnitude as Market Structure's own
# BOS/CHoCH counts: 0 (RELIANCE 1m, only 84 bars) up to 55 (RELIANCE 1h,
# 3460 bars), never zero across any timeframe with meaningful history,
# never hundreds.
#
# Response shape mirrors Market Structure's own two-sided
# latest_swing_high/latest_swing_low pattern (not Order Blocks' top-3
# list) -- there is exactly one active reference per side at any time,
# so "latest per side" is the natural shape, not a ranked selection.
#
# premium_discount annotation on each latest event reuses _pd_midpoint()
# exactly like Order Blocks does -- same range, no second computation.
#
# EXCLUDED from _overall()'s AND-logic, same reasoning as Market
# Structure/Order Blocks/Premium-Discount -- directional/contextual
# evidence, not a pass/fail favorability gate.
#
# confidence: unlike Market Structure/Order Blocks/Premium-Discount
# (all always "new", never downgraded), THIS check DOES get downgraded
# to "extrapolated" for index scope (approved 2026-08-23) -- its equal-
# pool tolerance directly reuses _SR_ATR_MULT, a number calibrated
# against real stock volatility (see the S/R section's own provenance
# comment), so it genuinely inherits a stock-tuned threshold, even
# indirectly. Every other Phase 2 check has no such number to
# extrapolate from; this one does.
# ---------------------------------------------------------------------

def _liq_sweep_walk(df: pd.DataFrame, timeframe: str) -> dict[str, Any]:
    """Walk-forward liquidity sweep detection -- see this section's own
    header comment for the full rule set (equal-pool tolerance, exact
    close condition, confirmation delay, independent retirement check).
    Returns every confirmed sweep event (not just the latest -- mirrors
    _ms_walk's own events list), each event's `bar` is its CONFIRM bar
    (the bar the event became known), not the wick bar."""
    highs, lows, closes = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    n = len(df)
    tol = _sr_tolerance_pct(df, timeframe)
    merged = _ms_alternating_swings(df)
    confirms_at: dict[int, list[tuple[str, float, int]]] = {}
    for idx, typ, price in merged:
        confirms_at.setdefault(idx + _SR_SWING_WIDTH, []).append((typ, price, idx))

    prev_h_price: float | None = None
    prev_l_price: float | None = None
    ref_h: tuple[float, int] | None = None
    ref_l: tuple[float, int] | None = None
    h_live = l_live = False
    h_equal = l_equal = False
    events: list[dict[str, Any]] = []
    skip_high_until = skip_low_until = -1

    for bar in range(n):
        for typ, price, idx in confirms_at.get(bar, []):
            if typ == "H":
                h_equal = prev_h_price is not None and abs(price - prev_h_price) / prev_h_price * 100 <= tol
                prev_h_price = price
                ref_h, h_live = (price, idx), True
                skip_high_until = -1
            else:
                l_equal = prev_l_price is not None and abs(price - prev_l_price) / prev_l_price * 100 <= tol
                prev_l_price = price
                ref_l, l_live = (price, idx), True
                skip_low_until = -1

        if h_live and ref_h is not None and closes[bar] > ref_h[0]:
            h_live = False
        if l_live and ref_l is not None and closes[bar] < ref_l[0]:
            l_live = False

        if h_live and ref_h is not None and bar > skip_high_until and bar > ref_h[1] + _SR_SWING_WIDTH:
            if highs[bar] > ref_h[0] and closes[bar] <= ref_h[0]:
                window_end = min(bar + _SR_OUTCOME_BARS, n - 1)
                confirmed_at = None
                for k in range(bar + 1, window_end + 1):
                    if closes[k] < lows[bar]:
                        confirmed_at = k
                        break
                skip_high_until = window_end
                if confirmed_at is not None:
                    events.append({
                        "side": "high", "direction": "bearish", "ref_price": round(ref_h[0], 2),
                        "bar": confirmed_at, "sweep_bar": bar, "is_equal_pool": h_equal,
                    })

        if l_live and ref_l is not None and bar > skip_low_until and bar > ref_l[1] + _SR_SWING_WIDTH:
            if lows[bar] < ref_l[0] and closes[bar] >= ref_l[0]:
                window_end = min(bar + _SR_OUTCOME_BARS, n - 1)
                confirmed_at = None
                for k in range(bar + 1, window_end + 1):
                    if closes[k] > highs[bar]:
                        confirmed_at = k
                        break
                skip_low_until = window_end
                if confirmed_at is not None:
                    events.append({
                        "side": "low", "direction": "bullish", "ref_price": round(ref_l[0], 2),
                        "bar": confirmed_at, "sweep_bar": bar, "is_equal_pool": l_equal,
                    })

    return {"events": events, "n_bars": n}


def _check_liquidity_sweeps(df: pd.DataFrame, timeframe: str) -> Check:
    # "new" here, then _downgrade_confidence() flips it to "extrapolated"
    # for index scope in _analyze_timeframe -- UNLIKE Market Structure/
    # Order Blocks/Premium-Discount, which stay "new" unconditionally.
    # See this section's own header comment for why this one check
    # differs (it inherits _SR_ATR_MULT indirectly via the equal-pool
    # tolerance).
    confidence = "new"
    if len(df) < _SR_SWING_WIDTH * 2 + 1:
        return {"status": "insufficient", "detail": "not enough bars to detect any swings", "confidence": confidence}

    walk = _liq_sweep_walk(df, timeframe)
    n = walk["n_bars"]
    events = walk["events"]
    pd_range = _pd_midpoint(_ms_walk(df))

    def _annotate(ev: dict[str, Any] | None) -> dict[str, Any] | None:
        if ev is None:
            return None
        sweep_bar = ev["sweep_bar"]
        confirmation_bar = ev["bar"]
        invalidated_bar = None
        for bar in range(confirmation_bar + 1, n):
            invalidated = (
                float(df["close"].iloc[bar]) > float(ev["ref_price"])
                if ev["direction"] == "bearish"
                else float(df["close"].iloc[bar]) < float(ev["ref_price"])
            )
            if invalidated:
                invalidated_bar = bar
                break
        sweep_candle = df.iloc[sweep_bar]
        confirmation_candle = df.iloc[confirmation_bar]
        penetration = (
            float(sweep_candle["high"]) - float(ev["ref_price"])
            if ev["side"] == "high"
            else float(ev["ref_price"]) - float(sweep_candle["low"])
        )
        return {
            "direction": ev["direction"],
            "side": ev["side"],
            "ref_price": ev["ref_price"],
            "recency_bars": n - 1 - confirmation_bar,
            "is_equal_pool": ev["is_equal_pool"],
            "lifecycle": "INVALIDATED" if invalidated_bar is not None else "ACTIVE",
            "sweep_at": pd.Timestamp(df["date"].iloc[sweep_bar]).isoformat(),
            "confirmed_at": pd.Timestamp(df["date"].iloc[confirmation_bar]).isoformat(),
            "invalidated_at": (
                pd.Timestamp(df["date"].iloc[invalidated_bar]).isoformat()
                if invalidated_bar is not None
                else None
            ),
            "penetration": round(penetration, 2),
            "penetration_pct": round(penetration / float(ev["ref_price"]) * 100, 2),
            "sweep_candle": {
                "open": round(float(sweep_candle["open"]), 2),
                "high": round(float(sweep_candle["high"]), 2),
                "low": round(float(sweep_candle["low"]), 2),
                "close": round(float(sweep_candle["close"]), 2),
                "volume": None if pd.isna(sweep_candle["volume"]) else round(float(sweep_candle["volume"]), 2),
            },
            "confirmation_candle": {
                "close": round(float(confirmation_candle["close"]), 2),
                "trigger": round(float(sweep_candle["low"] if ev["side"] == "high" else sweep_candle["high"]), 2),
            },
            "premium_discount": (
                ("premium" if ev["ref_price"] > pd_range[2] else "discount") if pd_range is not None else None
            ),
        }

    latest_high_ev = next((e for e in reversed(events) if e["side"] == "high"), None)
    latest_low_ev = next((e for e in reversed(events) if e["side"] == "low"), None)
    latest_sweep_high = _annotate(latest_high_ev)
    latest_sweep_low = _annotate(latest_low_ev)

    if not events:
        return {
            "status": "neutral",
            "detail": "no confirmed liquidity sweep in the fetched history",
            "confidence": confidence,
            "latest_sweep_high": None,
            "latest_sweep_low": None,
        }

    # Headline whichever side's event is more recent -- same "most
    # recent wins" convention as Market Structure's own single
    # latest_event, applied here across two independently-tracked sides.
    if latest_low_ev is None or (latest_high_ev is not None and latest_high_ev["bar"] > latest_low_ev["bar"]):
        headline, headline_out = latest_high_ev, latest_sweep_high
    else:
        headline, headline_out = latest_low_ev, latest_sweep_low
    detail = (
        f"{headline['direction'].capitalize()} sweep -- {headline['side']} liquidity at {headline['ref_price']:.2f} "
        f"swept and reversed, {headline_out['recency_bars']} bar(s) ago; {headline_out['lifecycle'].lower()}"
    )
    return {
        "status": "healthy" if headline_out["lifecycle"] == "ACTIVE" else "neutral",
        "detail": detail,
        "confidence": confidence,
        "latest_sweep_high": latest_sweep_high,
        "latest_sweep_low": latest_sweep_low,
    }


# ---------------------------------------------------------------------
# Price Location (Phase 2 capstone, approved 2026-08-24) -- a rollup of
# current spot's position using S/R proximity, Market Structure's latest
# BOS/CHoCH, Order Blocks, Premium/Discount, and Liquidity Sweeps, ALL
# already computed by the time this runs -- pure synthesis, no new zone/
# swing/ATR logic. Threaded the already-computed Check dicts in directly
# from _analyze_timeframe rather than recomputing any of them.
#
# `status` is its own vocabulary (same precedent as Market Structure's
# `structure` / Premium-Discount's `status`, not the generic
# healthy/neutral CheckStatus): one of AT_SUPPORT, NEAR_SUPPORT,
# MID_RANGE, NEAR_RESISTANCE, AT_RESISTANCE, BREAKOUT, BREAKDOWN, RETEST,
# insufficient. EXCLUDED from _overall()'s AND-logic, same reasoning as
# every other Phase 2 check.
#
# Precedence (first match wins -- a single authoritative source per
# category, not multiple signals voting on the same output, per this
# project's own explicit-AND-only/never-blended discipline):
#   1. BREAKOUT/BREAKDOWN -- market_structure.latest_event exists and
#      recency_bars <= _SR_OUTCOME_BARS (5, the same "just happened"
#      reaction window already established for S/R outcomes and
#      Liquidity Sweep confirmation -- not a new number). side=="high"
#      -> BREAKOUT, side=="low" -> BREAKDOWN.
#   2. RETEST -- else, if latest_event exists, spot is now within
#      sr_proximity's own tolerance_pct of that event's ref_price, AND
#      the break itself is not stale -- see _PRICE_LOCATION_RETEST_
#      LOOKBACK below.
#   3. AT_/NEAR_/MID_RANGE -- else, using sr_proximity's own already-
#      computed nearest_support/nearest_resistance/tolerance_pct: within
#      tolerance_pct -> AT_, within tolerance_pct*3 (reuses sr_
#      proximity's own existing `ideal_max` boundary, its own "healthy"
#      cutoff, not a new one) -> NEAR_, else MID_RANGE for whichever side
#      is closer; MID_RANGE outright if neither side qualifies.
#
# RETEST staleness cap (approved 2026-08-24): the original break must be
# no older than _PRICE_LOCATION_RETEST_LOOKBACK[timeframe] bars, else it
# falls through to the AT_/NEAR_/MID_RANGE branch instead -- an old break
# that price happens to revisit years later isn't the same concept as a
# genuine near-term retest. IMPORTANT PROVENANCE NOTE: these exact
# per-timeframe values (15m=200, 1h=250, 1d=250, 1w=104, 1m=uncapped)
# are NOT reused from an existing constant in this file -- grepped and
# confirmed none exists. They originate from the swing-based S/R
# replacement that was fully investigated/designed earlier this project
# but never approved or implemented (the codebase's actual S/R engine is
# still the clustering-based one this file already has). Introduced HERE
# as this check's own first real use, per explicit instruction, not
# silently invented and not actually "reuse" of prior code despite
# resembling it. 1m has no cap (None) -- "full fetched history" in the
# original design; 1m's own fetched window is already short enough
# (~3-9yr resampled) that an explicit bar cap would rarely bind anyway.
#
# Three annotations (informational, do NOT affect `status` -- same
# discipline as the primary category's own single-source precedence):
#   premium_discount -- copied directly from the Premium/Discount
#     check's own status ("premium"/"discount"), null if insufficient.
#   inside_order_block -- "bullish"/"bearish"/null: whichever OB's own
#     [low, high] currently contains spot, checked directly against the
#     already-computed bullish_obs/bearish_obs lists (containment only,
#     no new touch-detection).
#   recent_sweep -- "bullish"/"bearish"/null: whichever of latest_sweep_
#     high/latest_sweep_low is more recent, surfaced unconditionally (no
#     new staleness cutoff invented here -- recency_bars is already on
#     the annotation for the consumer to judge relevance itself).
#
# Live-checked before finalizing (RELIANCE/DCAL, 1d/1w/1m -- 15m/1h were
# Upstox not_connected at prototype time, handled by the same generic
# insufficient/not-available branch every other check already shares, no
# special-casing needed): genuinely varied output across 6 real results
# (NEAR_SUPPORT, RETEST x2, BREAKDOWN, AT_SUPPORT x2), annotations read
# as real synthesis (e.g. DCAL 1d: BREAKDOWN while still inside_order_
# block="bullish" -- a bullish zone visibly failing, exactly the kind of
# signal this rollup exists to surface).
#
# confidence: downgraded to "extrapolated" for index scope (approved
# 2026-08-24), same reasoning as Liquidity Sweeps -- both tolerance_pct
# and ideal_max (the AT_/NEAR_ boundaries) trace back to _SR_ATR_MULT, a
# stock-tuned number.
#
# Per-timeframe independent -- everything it reads is already per-
# timeframe.
# ---------------------------------------------------------------------

_PRICE_LOCATION_RETEST_LOOKBACK: dict[str, int | None] = {
    "15m": 200, "1h": 250, "1d": 250, "1w": 104, "1m": None,
}


def _check_price_location(
    df: pd.DataFrame,
    timeframe: str,
    sr: Check,
    market_structure: Check,
    order_blocks: Check,
    premium_discount: Check,
    liquidity_sweeps: Check,
) -> Check:
    confidence = "new"
    if sr["status"] == "insufficient":
        return {"status": "insufficient", "detail": "S/R not available for this timeframe", "confidence": confidence}

    spot = float(df["close"].iloc[-1])
    tol = sr.get("tolerance_pct")
    ideal_max = tol * 3 if tol is not None else None
    latest_event = market_structure.get("latest_event") if market_structure["status"] != "insufficient" else None
    lookback = _PRICE_LOCATION_RETEST_LOOKBACK[timeframe]

    status: str
    detail: str
    if latest_event is not None and latest_event["recency_bars"] <= _SR_OUTCOME_BARS:
        status = "BREAKOUT" if latest_event["side"] == "high" else "BREAKDOWN"
        detail = (
            f"{status} -- {latest_event['type'].upper()} vs {latest_event['side']} {latest_event['ref_price']:.2f}, "
            f"{latest_event['recency_bars']} bar(s) ago"
        )
    elif (
        latest_event is not None
        and tol is not None
        and abs(spot - latest_event["ref_price"]) / spot * 100 <= tol
        and (lookback is None or latest_event["recency_bars"] <= lookback)
    ):
        status = "RETEST"
        detail = (
            f"RETEST -- price back at broken {latest_event['side']} level {latest_event['ref_price']:.2f} "
            f"({latest_event['recency_bars']} bar(s) since break)"
        )
    else:
        dist_support = abs(spot - sr["nearest_support"]) / spot * 100 if sr.get("nearest_support") is not None else None
        dist_resistance = abs(spot - sr["nearest_resistance"]) / spot * 100 if sr.get("nearest_resistance") is not None else None
        candidates = []
        if dist_support is not None and ideal_max is not None and dist_support <= ideal_max:
            candidates.append(("SUPPORT", dist_support))
        if dist_resistance is not None and ideal_max is not None and dist_resistance <= ideal_max:
            candidates.append(("RESISTANCE", dist_resistance))
        if not candidates:
            status = "MID_RANGE"
            detail = "MID_RANGE -- no S/R zone close enough on either side"
        else:
            side, dist = min(candidates, key=lambda c: c[1])
            status = f"AT_{side}" if dist <= tol else f"NEAR_{side}"
            detail = f"{status} -- {dist:.2f}% from {side.lower()} (tolerance {tol:.2f}%, near-cap {ideal_max:.2f}%)"

    premium_discount_out = premium_discount.get("status") if premium_discount["status"] != "insufficient" else None

    inside_order_block = None
    if order_blocks["status"] == "healthy":
        for entry in order_blocks.get("bullish_obs", []):
            if entry.get("lifecycle") != "INVALIDATED" and entry["low"] <= spot <= entry["high"]:
                inside_order_block = "bullish"
                break
        if inside_order_block is None:
            for entry in order_blocks.get("bearish_obs", []):
                if entry.get("lifecycle") != "INVALIDATED" and entry["low"] <= spot <= entry["high"]:
                    inside_order_block = "bearish"
                    break

    recent_sweep = None
    if liquidity_sweeps["status"] == "healthy":
        hi = liquidity_sweeps.get("latest_sweep_high")
        lo = liquidity_sweeps.get("latest_sweep_low")
        hi = hi if hi and hi.get("lifecycle") == "ACTIVE" else None
        lo = lo if lo and lo.get("lifecycle") == "ACTIVE" else None
        if hi is not None and lo is not None:
            recent_sweep = "bearish" if hi["recency_bars"] < lo["recency_bars"] else "bullish"
        elif hi is not None:
            recent_sweep = "bearish"
        elif lo is not None:
            recent_sweep = "bullish"

    return {
        "status": status,
        "detail": detail,
        "confidence": confidence,
        "premium_discount": premium_discount_out,
        "inside_order_block": inside_order_block,
        "recent_sweep": recent_sweep,
    }


# ---------------------------------------------------------------------
# Timeframe Summary (Phase 2/UI capstone, approved 2026-08-24) -- a
# deterministic per-timeframe verdict TAG (spec Section 23's 8 Signal
# Types) plus a one-line plain-language reason, per Section 27's
# explainability requirement. NOT a new signal or score -- pure
# precedence logic over checks already computed this call.
#
# Inputs: only market_structure, price_location, and sr_proximity (for
# Reaction Classification via nearest_support_stats/nearest_resistance_
# stats' reactions[]). Order Blocks/Premium-Discount/Liquidity Sweeps
# are NOT threaded in separately -- Price Location already synthesized
# all three into its own premium_discount/inside_order_block/
# recent_sweep annotation fields (2026-08-24), so reusing THOSE instead
# of re-deriving from the three raw checks a second time is the more
# direct "don't recompute anything already available" choice, found
# during implementation (the original proposal named all three as
# separate inputs; this is a real simplification over that, not a
# scope cut -- the same three signals still reach the reason text,
# just via Price Location's own rollup rather than a second one).
#
# Precedence (first match wins -- one authoritative path per tag, same
# discipline as Price Location's own category logic):
#   1. price_location=="BREAKOUT" -> BREAKOUT_WATCH
#   2. price_location=="BREAKDOWN" -> BREAKDOWN_WATCH
#   3. price_location=="RETEST": market_structure.latest_event.type
#      "choch" -> REVERSAL_WATCH, "bos" -> PULLBACK_WATCH. Fires even
#      when market_structure.status=="transitional" -- a retest is
#      anchored to a specific past BOS/CHoCH event, independent of
#      whether the aggregate multi-swing label has caught up. Live-
#      confirmed (RELIANCE 1m, SUNPHARMA 1w): both showed transitional
#      structure + RETEST location, correctly got PULLBACK_WATCH rather
#      than falling through to NO_TRADE -- more information surfaced
#      than the blanket fallback would give.
#   4. market_structure.status=="transitional" -> NO_TRADE.
#   5. market_structure.status=="bullish": price_location in
#      (AT_SUPPORT, NEAR_SUPPORT) AND the MOST RECENT reaction at
#      nearest_support_stats (by bar_recency, smallest wins) is NOT
#      BREAKDOWN/FAILED_BREAKDOWN -> LONG_SETUP; else WAIT.
#   6. market_structure.status=="bearish": symmetric using nearest_
#      resistance_stats and BREAKOUT/FAILED_BREAKOUT -> SHORT_SETUP;
#      else WAIT.
#
# Live-validated (10 symbols -- RELIANCE/DCAL/TCS/INFY/HDFCBANK/
# TATAMOTORS/ADANIENT/SUNPHARMA/BAJFINANCE/ITC -- 29 valid timeframe
# results): NO_TRADE 13, BREAKDOWN_WATCH 6, PULLBACK_WATCH 3,
# BREAKOUT_WATCH 3, WAIT 2, LONG_SETUP 1, REVERSAL_WATCH 1. SHORT_SETUP
# didn't fire live that day (real market skew, not a bug) -- confirmed
# reachable via a direct constructed check instead (bearish structure +
# AT_RESISTANCE + STRONG_REJECTION -> SHORT_SETUP, as designed). Also
# saw ADANIENT/BAJFINANCE 1m: market_structure.status=="bearish" (the
# lagging aggregate label) with price_location=="BREAKOUT" (a fresh
# bullish close-beyond) firing anyway -- real and expected: a single-bar
# close-beyond can fire before the multi-swing HH/HL/LH/LL relabeling
# catches up, and BREAKOUT/BREAKDOWN's top precedence surfaces that
# more-timely event rather than deferring to the stale aggregate label.
#
# Reason text folds in Order Blocks/Premium-Discount/Liquidity Sweeps as
# SUPPORTING CONTEXT ONLY (via price_location's own three annotation
# fields) -- they never influence which tag fires, keeping one
# authoritative source per category rather than five signals voting on
# the same output. Omits whichever of the three aren't present for this
# touch, same honest-degradation convention as every other detail string
# in this file.
#
# EXCLUDED from _overall()'s AND-logic, same reasoning as every other
# Phase 2 check -- a signal-type tag is not a pass/fail favorability
# gate.
#
# confidence: "new", downgraded to "extrapolated" for index scope
# (approved 2026-08-24) -- inherits Price Location's own downgrade
# (BREAKOUT/BREAKDOWN/RETEST/LONG_SETUP/SHORT_SETUP branches all key off
# price_location.status, which is itself downgraded via _SR_ATR_MULT).
#
# "1D only -- not cross-timeframe" scope labeling is NOT computed here
# -- purely a per-timeframe display string the frontend already has via
# its own TIMEFRAME_LABELS constant, no backend field needed.
# ---------------------------------------------------------------------


def _latest_reaction_category(stats: dict[str, Any] | None) -> str | None:
    """The most recent (smallest bar_recency) Reaction Classification
    category at a zone, or None if the zone has no classified touches
    yet. Shared by the LONG_SETUP/SHORT_SETUP qualifier below."""
    if not stats or not stats.get("reactions"):
        return None
    return min(stats["reactions"], key=lambda r: r["bar_recency"])["category"]


def _summary_context_fragments(price_location: Check) -> list[str]:
    """Supporting-context clauses for the reason text, reusing Price
    Location's own already-synthesized OB/Premium-Discount/Sweeps
    annotations -- never re-derived from the raw checks a second time."""
    frags: list[str] = []
    pd = price_location.get("premium_discount")
    if pd:
        frags.append(f"in {pd}")
    ob = price_location.get("inside_order_block")
    if ob:
        frags.append(f"inside a {ob} order block")
    sweep = price_location.get("recent_sweep")
    if sweep:
        frags.append(f"recent {sweep} liquidity sweep")
    return frags


def _check_timeframe_summary(market_structure: Check, price_location: Check, sr: Check) -> Check:
    confidence = "new"
    if market_structure["status"] == "insufficient" or price_location["status"] == "insufficient":
        return {"status": "insufficient", "detail": "not enough data to summarize this timeframe", "confidence": confidence}

    ms_status = market_structure["status"]
    pl_status = price_location["status"]
    context = _summary_context_fragments(price_location)
    context_str = (" -- " + ", ".join(context)) if context else ""

    status: str
    detail: str
    if pl_status == "BREAKOUT":
        status = "BREAKOUT_WATCH"
        detail = f"Fresh bullish break, watching for follow-through{context_str}"
    elif pl_status == "BREAKDOWN":
        status = "BREAKDOWN_WATCH"
        detail = f"Fresh bearish break, watching for follow-through{context_str}"
    elif pl_status == "RETEST":
        latest_event = market_structure.get("latest_event")
        event_type = latest_event["type"] if latest_event else None
        if event_type == "choch":
            status = "REVERSAL_WATCH"
            detail = f"Retesting a character-change level -- possible reversal in progress{context_str}"
        else:
            status = "PULLBACK_WATCH"
            detail = f"Retesting broken structure as trend continuation{context_str}"
    elif ms_status == "transitional":
        status = "NO_TRADE"
        detail = f"No clear directional structure ({pl_status.replace('_', ' ').lower()}){context_str}"
    elif ms_status == "bullish":
        if pl_status in ("AT_SUPPORT", "NEAR_SUPPORT"):
            cat = _latest_reaction_category(sr.get("nearest_support_stats"))
            if cat not in ("BREAKDOWN", "FAILED_BREAKDOWN"):
                status = "LONG_SETUP"
                cat_str = f", last reaction {cat}" if cat else ""
                detail = f"Bullish structure at support{cat_str}{context_str}"
            else:
                status = "WAIT"
                detail = f"Bullish structure at support, but last reaction was {cat}{context_str}"
        else:
            status = "WAIT"
            detail = f"Bullish structure, price is {pl_status.replace('_', ' ').lower()}{context_str}"
    else:
        if pl_status in ("AT_RESISTANCE", "NEAR_RESISTANCE"):
            cat = _latest_reaction_category(sr.get("nearest_resistance_stats"))
            if cat not in ("BREAKOUT", "FAILED_BREAKOUT"):
                status = "SHORT_SETUP"
                cat_str = f", last reaction {cat}" if cat else ""
                detail = f"Bearish structure at resistance{cat_str}{context_str}"
            else:
                status = "WAIT"
                detail = f"Bearish structure at resistance, but last reaction was {cat}{context_str}"
        else:
            status = "WAIT"
            detail = f"Bearish structure, price is {pl_status.replace('_', ' ').lower()}{context_str}"

    return {"status": status, "detail": detail, "confidence": confidence}


# ---------------------------------------------------------------------
# Consolidation tightness -- two techniques, because that's what's
# actually proven at each end (see module docstring).
# ---------------------------------------------------------------------


def _atr(df: pd.DataFrame, period: int) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    prev_close = close.shift(1)
    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    return tr.rolling(period).mean()


_CONSOLIDATION_RATIO_SPECS = {
    "15m": {"window": 20, "atr_period": 60, "max_ratio": 2.0, "confidence": "new"},
    "1h": {"window": 15, "atr_period": 50, "max_ratio": 2.0, "confidence": "new"},
    "1d": {"window": 15, "atr_period": 50, "max_ratio": 2.0, "confidence": "new"},
}
_COMPRESSION_SPECS = {
    "1w": {"window": 8, "max_range": 0.10, "max_erratic": 2, "confidence": "proven"},
    "1m": {"window": 6, "max_range": 0.25, "max_erratic": 1, "confidence": "proven"},
}


def _check_consolidation_ratio(df: pd.DataFrame, timeframe: str) -> Check:
    spec = _CONSOLIDATION_RATIO_SPECS[timeframe]
    window, atr_period = spec["window"], spec["atr_period"]
    if len(df) < atr_period + window:
        return {"status": "insufficient", "detail": "not enough bars for the ATR/range window", "confidence": spec["confidence"]}
    atr_now = float(_atr(df, atr_period).iloc[-1])
    if not atr_now or pd.isna(atr_now):
        return {"status": "insufficient", "detail": "ATR unavailable", "confidence": spec["confidence"]}
    recent = df.iloc[-window:]
    ratio = float(recent["high"].max() - recent["low"].min()) / atr_now
    status = "healthy" if ratio <= spec["max_ratio"] else "neutral"
    return {
        "status": status,
        "detail": f"{window}-bar range is {ratio:.2f}x ATR({atr_period}) -- {'tight' if status == 'healthy' else 'not yet tight'}",
        "confidence": spec["confidence"],
        "range_atr_ratio": round(ratio, 3),
    }


def _check_consolidation_compression(df: pd.DataFrame, timeframe: str) -> Check:
    spec = _COMPRESSION_SPECS[timeframe]
    window = spec["window"]
    if len(df) < window:
        return {"status": "insufficient", "detail": f"fewer than {window} bars to assess compression", "confidence": spec["confidence"]}
    seg = df.iloc[-window:]
    ranges = (seg["high"] - seg["low"]) / seg["close"]
    erratic = int((ranges > spec["max_range"]).sum())
    half = window // 2
    first_avg, second_avg = float(ranges.iloc[:half].mean()), float(ranges.iloc[half:].mean())
    contracting = second_avg < first_avg
    if contracting and erratic <= spec["max_erratic"]:
        status, detail = "healthy", f"ranges genuinely contracting ({first_avg * 100:.1f}% -> {second_avg * 100:.1f}%), {erratic} erratic bar(s)"
    elif erratic > spec["max_erratic"]:
        status, detail = "neutral", f"{erratic} erratic bar(s) (>{spec['max_range'] * 100:.0f}% range) -- not genuinely compressing"
    else:
        status, detail = "neutral", f"ranges not consistently contracting ({first_avg * 100:.1f}% -> {second_avg * 100:.1f}%)"
    return {
        "status": status,
        "detail": detail,
        "confidence": spec["confidence"],
        "first_half_avg_range_pct": round(first_avg * 100, 2),
        "second_half_avg_range_pct": round(second_avg * 100, 2),
    }


def _check_consolidation(df: pd.DataFrame, timeframe: str) -> Check:
    if timeframe in _CONSOLIDATION_RATIO_SPECS:
        return _check_consolidation_ratio(df, timeframe)
    return _check_consolidation_compression(df, timeframe)


# ---------------------------------------------------------------------
# Volume confirmation
# ---------------------------------------------------------------------

_VOLUME_SPECS = {
    "15m": {"avg_period": 20, "confidence": "new"},
    "1h": {"avg_period": 20, "confidence": "new"},
    "1d": {"avg_period": 20, "confidence": "proven"},
    "1w": {"avg_period": 8, "confidence": "new"},
    "1m": {"avg_period": 6, "confidence": "new"},
}
_STRONG_REL_VOL = 1.5  # unchanged across every timeframe -- see module docstring


def _check_volume_confirmation(df: pd.DataFrame, timeframe: str) -> Check:
    spec = _VOLUME_SPECS[timeframe]
    period = spec["avg_period"]
    if "volume" not in df.columns or df["volume"].isna().all():
        return {"status": "insufficient", "detail": "no volume data for this symbol/timeframe", "confidence": spec["confidence"]}
    if len(df) < period + 1:
        return {"status": "insufficient", "detail": f"fewer than {period} bars to assess relative volume", "confidence": spec["confidence"]}
    avg_vol = float(df["volume"].iloc[-period - 1 : -1].mean())
    latest_vol = float(df["volume"].iloc[-1])
    if not avg_vol:
        return {"status": "insufficient", "detail": "average volume is zero", "confidence": spec["confidence"]}
    rel_vol = latest_vol / avg_vol
    status = "healthy" if rel_vol >= _STRONG_REL_VOL else "neutral"
    return {
        "status": status,
        "detail": f"latest bar at {rel_vol:.2f}x the {period}-bar average volume",
        "confidence": spec["confidence"],
        "relative_volume": round(rel_vol, 3),
    }


# ---------------------------------------------------------------------
# ADX (trend strength)
# ---------------------------------------------------------------------

_ADX_PERIOD = 14
_ADX_THRESHOLD = 25.0
_ADX_MIN_BARS = _ADX_PERIOD * 3  # DI+/DI-/DX/ADX is a triple Wilder-smoothing chain -- needs real data past all three seeds, not just the first


def _wilder_adx(df: pd.DataFrame, period: int) -> np.ndarray:
    """DI+/DI-/DX/ADX via Quantora's own proven Wilder smoother
    (app/engines/indicators/rsi.py::_wilder_smooth), not TAOS's
    simplified rolling-mean version -- see module docstring."""
    high, low, close = df["high"], df["low"], df["close"]
    prev_high, prev_low, prev_close = high.shift(1), low.shift(1), close.shift(1)

    up_move = (high - prev_high).to_numpy()
    down_move = (prev_low - low).to_numpy()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1).to_numpy()

    atr = _wilder_smooth(tr, period)
    plus_dm_smoothed = _wilder_smooth(plus_dm, period)
    minus_dm_smoothed = _wilder_smooth(minus_dm, period)

    with np.errstate(divide="ignore", invalid="ignore"):
        plus_di = 100 * plus_dm_smoothed / atr
        minus_di = 100 * minus_dm_smoothed / atr
        dx = 100 * np.abs(plus_di - minus_di) / (plus_di + minus_di)

    return _wilder_smooth(dx, period)


def _check_adx(df: pd.DataFrame, timeframe: str) -> Check:
    confidence = "new"
    if len(df) < _ADX_MIN_BARS:
        return {"status": "insufficient", "detail": "not enough bars for ADX(14)", "confidence": confidence}
    adx_now = float(_wilder_adx(df, _ADX_PERIOD)[-1])
    if np.isnan(adx_now):
        return {"status": "insufficient", "detail": "ADX unavailable", "confidence": confidence}
    status = "healthy" if adx_now > _ADX_THRESHOLD else "neutral"
    return {
        "status": status,
        "detail": f"ADX(14) at {adx_now:.1f} -- {'trending' if status == 'healthy' else 'weak/borderline trend'}",
        "confidence": confidence,
        "adx": round(adx_now, 2),
    }


# ---------------------------------------------------------------------
# RSI -- "room to move", not raw overbought/oversold
# ---------------------------------------------------------------------

_RSI_PERIOD = 14


def _check_rsi_room(df: pd.DataFrame, timeframe: str) -> Check:
    confidence = "new"
    if len(df) < _RSI_PERIOD + 1:
        return {"status": "insufficient", "detail": "not enough bars for RSI(14)", "confidence": confidence}
    rsi_now = wilder_rsi(df["close"], _RSI_PERIOD).iloc[-1]
    if pd.isna(rsi_now):
        return {"status": "insufficient", "detail": "RSI unavailable", "confidence": confidence}
    rsi_now = float(rsi_now)
    if 30 <= rsi_now <= 70:
        status, detail = "healthy", f"RSI {rsi_now:.1f} -- has room to move (30-70 band)"
    elif rsi_now > 70:
        status, detail = "neutral", f"RSI {rsi_now:.1f} -- overbought, limited room to extend further"
    else:
        status, detail = "neutral", f"RSI {rsi_now:.1f} -- oversold, momentum not yet established"
    return {"status": status, "detail": detail, "confidence": confidence, "rsi": round(rsi_now, 2)}


# ---------------------------------------------------------------------
# Velocity -- ATR-normalized ROC, compared across two windows since a
# single reading can't be "accelerating" on its own.
# ---------------------------------------------------------------------

_VELOCITY_N = {"15m": 10, "1h": 10, "1d": 10, "1w": 6, "1m": 4}
_VELOCITY_ATR_PERIOD = 14
_VELOCITY_FLAT_THRESHOLD = 1.0


def _check_velocity(df: pd.DataFrame, timeframe: str) -> Check:
    confidence = "new"
    n = _VELOCITY_N[timeframe]
    if len(df) < 2 * n + _VELOCITY_ATR_PERIOD + 1:
        return {"status": "insufficient", "detail": "not enough bars for the velocity window", "confidence": confidence}
    atr_series = _atr(df, _VELOCITY_ATR_PERIOD)
    atr_now, atr_prior = float(atr_series.iloc[-1]), float(atr_series.iloc[-1 - n])
    if not atr_now or pd.isna(atr_now) or not atr_prior or pd.isna(atr_prior):
        return {"status": "insufficient", "detail": "ATR unavailable for velocity", "confidence": confidence}
    close = df["close"]
    velocity_now = (float(close.iloc[-1]) - float(close.iloc[-1 - n])) / atr_now
    velocity_prior = (float(close.iloc[-1 - n]) - float(close.iloc[-1 - 2 * n])) / atr_prior
    if abs(velocity_now) < _VELOCITY_FLAT_THRESHOLD:
        status, detail = "neutral", f"net move over {n} bars is {velocity_now:+.2f}x ATR({_VELOCITY_ATR_PERIOD}) -- flat"
    elif abs(velocity_now) >= abs(velocity_prior):
        status, detail = "healthy", f"velocity {velocity_now:+.2f}x ATR (was {velocity_prior:+.2f}x) -- accelerating"
    else:
        status, detail = "neutral", f"velocity {velocity_now:+.2f}x ATR (was {velocity_prior:+.2f}x) -- decelerating"
    return {
        "status": status,
        "detail": detail,
        "confidence": confidence,
        "velocity_now": round(velocity_now, 3),
        "velocity_prior": round(velocity_prior, 3),
    }


# ---------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------


def _bars_to_df(bars: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(bars)
    if len(df) == 0:
        return df
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values("date").reset_index(drop=True)


def _overall(*checks: Check) -> str:
    # not_applicable (index Volume) is excluded from the AND entirely --
    # neither a pass nor a fail, it's a check that doesn't exist for this
    # instrument type. insufficient still forces the whole timeframe to
    # insufficient_data, unchanged -- that's a real data gap, not a
    # structural mismatch.
    statuses = [c["status"] for c in checks if c["status"] != "not_applicable"]
    if "insufficient" in statuses:
        return "insufficient_data"
    # Explicit AND -- every check healthy, or it's not ready. Not a score;
    # same discipline as stage_b_v2's own _derive_expansion_readiness.
    # Generalizes to any number of checks unchanged -- was 3-way, now
    # 6-way with ADX/RSI/Velocity added, no restructuring needed here.
    return "ready" if all(s == "healthy" for s in statuses) else "not_ready"


def _downgrade_confidence(check: Check) -> Check:
    """Index scope only (see module docstring's INDEX SCOPE section) --
    every threshold-based check's confidence becomes "extrapolated"
    since none of the stock-tuned numbers were validated against index
    price behavior. Leaves "n/a" alone (a genuinely unavailable
    timeframe never had a threshold applied at all, nothing to flag)."""
    if check["confidence"] == "n/a":
        return check
    return {**check, "confidence": "extrapolated"}


def _analyze_timeframe(name: str, timeframe: str, market: str = "stock") -> dict:
    res = get_index_quicklook_chart(name, timeframe) if market == "index" else get_stock_quicklook_chart(name, timeframe)
    if not res.get("available"):
        insufficient = {"status": "insufficient", "detail": res.get("reason") or "not available", "confidence": "n/a"}
        return {
            "overall": "insufficient_data",
            "sr_proximity": insufficient,
            "consolidation": insufficient,
            "volume": insufficient,
            "adx": insufficient,
            "rsi_room": insufficient,
            "velocity": insufficient,
            "market_structure": insufficient,
            "order_blocks": insufficient,
            "premium_discount": insufficient,
            "liquidity_sweeps": insufficient,
            "price_location": insufficient,
            "timeframe_summary": insufficient,
        }
    df = _bars_to_df(res.get("bars") or [])
    sr = _check_sr_proximity(df, timeframe)
    consolidation = _check_consolidation(df, timeframe)
    adx = _check_adx(df, timeframe)
    rsi_room = _check_rsi_room(df, timeframe)
    velocity = _check_velocity(df, timeframe)
    market_structure = _check_market_structure(df, timeframe)
    order_blocks = _check_order_blocks(df, timeframe)
    premium_discount = _check_premium_discount(df, timeframe)
    liquidity_sweeps = _check_liquidity_sweeps(df, timeframe)
    price_location = _check_price_location(df, timeframe, sr, market_structure, order_blocks, premium_discount, liquidity_sweeps)
    timeframe_summary = _check_timeframe_summary(market_structure, price_location, sr)
    if market == "index":
        # Indices aren't traded instruments -- Upstox returns a literal 0
        # for index candle volume on every bar (confirmed live, not
        # assumed). "not_applicable", not "insufficient": this isn't a
        # data gap, the check doesn't exist for this instrument type --
        # see _overall()'s handling above.
        volume: Check = {"status": "not_applicable", "detail": "indices have no traded volume of their own", "confidence": "n/a"}
        sr = _downgrade_confidence(sr)
        consolidation = _downgrade_confidence(consolidation)
        adx = _downgrade_confidence(adx)
        rsi_room = _downgrade_confidence(rsi_room)
        velocity = _downgrade_confidence(velocity)
        # market_structure/order_blocks/premium_discount deliberately NOT
        # downgraded -- see their own section header comments for why (no
        # stock-tuned threshold exists in any of them to extrapolate from).
        # liquidity_sweeps IS downgraded (approved 2026-08-23) -- unlike
        # those three, it inherits _SR_ATR_MULT indirectly via the
        # equal-pool tolerance, a genuinely stock-tuned number. See its
        # own section header comment.
        liquidity_sweeps = _downgrade_confidence(liquidity_sweeps)
        # price_location IS downgraded too (approved 2026-08-24), same
        # reasoning as liquidity_sweeps -- its AT_/NEAR_ boundaries reuse
        # tolerance_pct/ideal_max, both _SR_ATR_MULT-derived.
        price_location = _downgrade_confidence(price_location)
        # timeframe_summary IS downgraded too (approved 2026-08-24) --
        # it inherits price_location's own downgrade (several of its
        # branches key directly off price_location.status).
        timeframe_summary = _downgrade_confidence(timeframe_summary)
    else:
        volume = _check_volume_confirmation(df, timeframe)
    return {
        # market_structure, order_blocks, premium_discount,
        # liquidity_sweeps, price_location, and timeframe_summary are NOT
        # AND-logic inputs -- see their own section header comments. All
        # six carry directional/contextual vocabulary, not a pass/fail
        # favorability gate, and including them would silently make
        # "ready" harder to reach for every existing symbol as a side
        # effect of adding new, still-unvalidated checks.
        "overall": _overall(sr, consolidation, volume, adx, rsi_room, velocity),
        "sr_proximity": sr,
        "consolidation": consolidation,
        "volume": volume,
        "adx": adx,
        "rsi_room": rsi_room,
        "velocity": velocity,
        "market_structure": market_structure,
        "order_blocks": order_blocks,
        "premium_discount": premium_discount,
        "liquidity_sweeps": liquidity_sweeps,
        "price_location": price_location,
        "timeframe_summary": timeframe_summary,
    }


# ---------------------------------------------------------------------
# Phase 3 -- Top-Down Cross-Timeframe Synthesis (approved 2026-08-26).
# ONE combined verdict per symbol, built entirely from the 5 timeframes'
# own already-computed market_structure/timeframe_summary/price_location
# -- pure post-processing, no new detection, no composite score. Three
# tiers, each with a distinct job (not a symmetric 5-way vote):
#   Tier 1 HTF_BIAS       -- 1m + 1w (co-primary), 1d tie-break only
#   Tier 2 CURRENT_PHASE  -- 1d read against HTF_BIAS
#   Tier 3 ENTRY_TRIGGER  -- 1h (primary) / 15m (fallback) read against
#                            HTF_BIAS, produces the final STATUS
#
# Why three tiers, not one blended combination: the spec's own wording
# ("Monthly/Weekly primarily, Daily secondary") doesn't read as a 3-way
# bias vote (Daily as a third bias-voter would just dilute Monthly/
# Weekly's primacy) -- it reads as "Daily's job is secondary TO
# establishing bias", i.e. Daily's real job is interpreting AGAINST the
# bias (Tier 2), not voting on it. Reusing Daily twice (once as a bias-
# voter, once as a phase-interpreter) would be redundant.
#
# Tier 1 -- HTF_BIAS, from 1m.market_structure.status and
# 1w.market_structure.status (each bullish/bearish/transitional/
# insufficient):
#   1. Drop any "insufficient" reading -- no opinion, not a vote against.
#   2. Nothing left with an opinion -> "insufficient" if BOTH were
#      insufficient, else "transitional" (only transitional remains).
#   3. Exactly one has a real opinion -> that value ("single-timeframe").
#      This is the DOMINANT real-world case (Monthly's swing detection
#      needs more history than Weekly's to resolve, so Monthly reads
#      insufficient far more often) -- live-checked across 41 symbols.
#   4. Both have opinions and agree -> that value ("aligned").
#   5. Both have opinions and DISAGREE -- the hard case, not hand-waved:
#      check 1d.market_structure.status. Matches either -> that one
#      wins ("tie-broken by daily"). Matches neither (transitional/
#      insufficient/still different) -> HTF_BIAS = "mixed", reported
#      honestly, never forced into either direction. Live-checked: GAIL
#      (monthly bearish, weekly bullish, daily transitional) produced
#      exactly this "mixed" result.
#
# Tier 2 -- CURRENT_PHASE, from HTF_BIAS + 1d.market_structure.status:
#   HTF_BIAS bullish/bearish, 1d matches it       -> "trend continuation"
#   HTF_BIAS bullish/bearish, 1d is the opposite  -> "pullback against HTF bias"
#   1d transitional                               -> "consolidating within HTF trend"
#   1d insufficient                               -> "daily context unavailable"
#   HTF_BIAS mixed/transitional (nothing to compare against) -> "no clear HTF context to compare against"
#   HTF_BIAS insufficient                         -> "insufficient"
#   Live-checked: AXISBANK (monthly bullish, daily bearish) produced
#   "pullback against HTF bias" -- the exact "Weekly bullish, 1H bearish
#   pullback" pattern from the original spec example, occurring here at
#   the Monthly-vs-Daily level.
#
# Tier 3 -- ENTRY_TRIGGER + final STATUS, from HTF_BIAS + 1h/15m
# timeframe_summary.status:
#   1. ltf = 1h if it has real data, else 15m, else None.
#   2. ltf is None -> STATUS = "WAIT" (no timing data at all; acting on
#      bias alone with zero entry-timing confirmation is exactly the
#      context-free trade this feature exists to prevent).
#   3. ltf's tag is one of the 4 actionable-directional tags
#      (LONG_SETUP/BREAKOUT_WATCH=bullish, SHORT_SETUP/BREAKDOWN_WATCH=
#      bearish):
#        direction matches HTF_BIAS  -> STATUS = that tag, unchanged
#          (HTF-confirmed, the strongest form of the signal).
#        direction OPPOSES HTF_BIAS  -> RECLASSIFIED to "PULLBACK_WATCH"
#          -- a countertrend LTF setup against a real bias is reframed
#          as a pullback opportunity, not presented as a fresh trade
#          (this is what makes a 9th tag unnecessary -- see below).
#        HTF_BIAS has no opinion (mixed/transitional/insufficient) ->
#          DOWNGRADED to "WAIT" -- no bias to confirm a directional
#          trade against.
#   4. ltf's tag is already non-committal (WAIT/NO_TRADE/PULLBACK_WATCH/
#      REVERSAL_WATCH) -> passes through unchanged regardless of bias --
#      these never claimed to be a fresh trade to begin with.
#   Verified via direct constructed checks (Upstox's 1h/15m feed is down
#   for every symbol in this environment, so this tier couldn't be
#   live-validated the same way as Tiers 1-2): bullish bias + 1h
#   SHORT_SETUP -> PULLBACK_WATCH; transitional/mixed bias + LONG_SETUP
#   -> WAIT (both); bullish bias + 1h LONG_SETUP -> LONG_SETUP unchanged;
#   bearish bias + 1h PULLBACK_WATCH -> unchanged; 1h insufficient + 15m
#   BREAKDOWN_WATCH -> fallback works, BREAKDOWN_WATCH.
#
# No 9th tag: every combination above resolves into the existing 8-tag
# vocabulary (or "insufficient") -- confirmed by enumerating every
# {HTF_BIAS state} x {ENTRY_TRIGGER state} combination. The
# reclassification step (opposing -> PULLBACK_WATCH, no-bias -> WAIT)
# is specifically what makes this true; without it a 9th "conflicting
# setup" tag would have been needed.
#
# KEY_LOCATION: 1d.price_location, reused directly (status + detail
# only, a lightweight copy) -- NOT the entry-trigger timeframe's own
# price_location. Daily is the standard "where is price right now"
# reference in every methodology; 1h/15m zones are too short-term/noisy
# to be the "key" level, Monthly/Weekly too coarse. Daily serves double
# duty: Tier 2 interprets Daily's STRUCTURE against HTF_BIAS, while
# KEY_LOCATION reports Daily's own LOCATION as a factual zone reference
# -- two different questions, same source timeframe, no redundancy.
#
# Explainability (Section 27): `detail` chains all 3 tiers' own reasons
# in one string -- every clause traces to an already-computed field,
# nothing opaque, not a composite score.
#
# EXCLUDED from any timeframe's own overall AND-logic (this is symbol-
# level, not per-timeframe, so there's no such logic to exclude it
# from anyway) -- own vocabulary (the 8-tag set), not pass/fail.
#
# confidence: "new", downgraded to "extrapolated" for index scope in
# analyze_trend() below -- same inheritance-chain reasoning as every
# downstream check this session (it's built entirely from checks that
# are themselves already downgraded for index scope).
# ---------------------------------------------------------------------

_ACTIONABLE_DIRECTION: dict[str, str] = {
    "LONG_SETUP": "bullish",
    "BREAKOUT_WATCH": "bullish",
    "SHORT_SETUP": "bearish",
    "BREAKDOWN_WATCH": "bearish",
}


def _htf_bias(timeframes: dict) -> tuple[str, str, str | None]:
    """Third return value, `basis`, is a compact "(source)" label for the
    banner UI (approved 2026-08-26) -- e.g. "Monthly" or "M bearish · W
    bullish" -- kept as its own structured field rather than making the
    frontend regex-parse the prose `detail` string for the same info."""
    m1 = timeframes["1m"]["market_structure"]["status"]
    w1 = timeframes["1w"]["market_structure"]["status"]
    d1 = timeframes["1d"]["market_structure"]["status"]
    opinions = [s for s in (m1, w1) if s in ("bullish", "bearish")]
    if not opinions:
        if m1 == "insufficient" and w1 == "insufficient":
            return "insufficient", "monthly and weekly both insufficient", None
        return "transitional", f"monthly={m1}, weekly={w1}, no directional opinion", "Monthly + Weekly"
    if len(opinions) == 1:
        src = "monthly" if m1 in ("bullish", "bearish") else "weekly"
        basis = "Monthly" if src == "monthly" else "Weekly"
        return opinions[0], f"only {src} has an opinion ({opinions[0]}); the other is {m1 if src == 'weekly' else w1}", basis
    if opinions[0] == opinions[1]:
        return opinions[0], f"monthly and weekly aligned ({opinions[0]})", "Monthly + Weekly"
    if d1 in opinions:
        # Bug fix (2026-08-27): "Monthly + Weekly (Daily tie-break)" read
        # as if Monthly and Weekly had AGREED -- exactly the opposite of
        # what happened here (they conflicted; Daily broke the tie).
        # Spell out both original opinions so the conflict is unambiguous.
        return d1, f"monthly={m1}, weekly={w1} conflict; daily={d1} tie-breaks", f"Daily tie-break: Monthly {m1} vs Weekly {w1}"
    return "mixed", f"monthly={m1}, weekly={w1} conflict; daily={d1} does not resolve it", f"M {m1} · W {w1}"


def _current_phase(timeframes: dict, bias: str) -> tuple[str, str]:
    d1 = timeframes["1d"]["market_structure"]["status"]
    if bias in ("bullish", "bearish"):
        if d1 == bias:
            return "trend continuation", f"daily={d1} matches HTF bias"
        if d1 in ("bullish", "bearish"):
            return "pullback against HTF bias", f"daily={d1} opposes HTF bias={bias}"
        if d1 == "transitional":
            return "consolidating within HTF trend", "daily transitional"
        return "daily context unavailable", "daily insufficient"
    if bias == "insufficient":
        return "insufficient", "no HTF bias to compare against"
    return "no clear HTF context to compare against", f"daily={d1}, but HTF bias itself is {bias}"


def _entry_trigger(timeframes: dict, bias: str) -> tuple[str | None, str, str, str]:
    ltf_tf = None
    for candidate in ("1h", "15m"):
        if timeframes[candidate]["timeframe_summary"]["status"] != "insufficient":
            ltf_tf = candidate
            break
    if ltf_tf is None:
        return None, "insufficient", "no 1H or 15m data available", "WAIT"

    tag = timeframes[ltf_tf]["timeframe_summary"]["status"]
    if tag in _ACTIONABLE_DIRECTION:
        tag_dir = _ACTIONABLE_DIRECTION[tag]
        if bias in ("bullish", "bearish") and tag_dir != bias:
            return ltf_tf, tag, f"{tag} on {ltf_tf} opposes HTF bias={bias} -- reclassified", "PULLBACK_WATCH"
        if bias not in ("bullish", "bearish"):
            return ltf_tf, tag, f"{tag} on {ltf_tf} but HTF bias={bias} (no confirmation) -- downgraded", "WAIT"
        return ltf_tf, tag, f"{tag} on {ltf_tf} aligned with HTF bias={bias}", tag
    return ltf_tf, tag, f"{tag} on {ltf_tf} (non-committal)", tag


def _synthesize_top_down(timeframes: dict) -> Check:
    bias, bias_detail, bias_basis = _htf_bias(timeframes)
    phase, phase_detail = _current_phase(timeframes, bias)
    ltf_tf, raw_tag, trigger_detail, status = _entry_trigger(timeframes, bias)
    kl = timeframes["1d"]["price_location"]
    key_location = {"status": kl.get("status"), "detail": kl.get("detail")}
    detail = f"HTF bias: {bias} ({bias_detail}). {phase} ({phase_detail}). Entry: {trigger_detail}. -> {status}."
    return {
        "status": status,
        "detail": detail,
        "confidence": "new",
        "htf_bias": {"status": bias, "detail": bias_detail, "basis": bias_basis},
        "current_phase": {"status": phase, "detail": phase_detail},
        "key_location": key_location,
        "entry_trigger": {"timeframe": ltf_tf, "raw_tag": raw_tag, "detail": trigger_detail},
    }


def analyze_trend(name: str, market: str = "stock") -> dict:
    timeframes = {tf: _analyze_timeframe(name, tf, market) for tf in _TIMEFRAMES}
    _mark_confluence(timeframes)
    top_down_summary = _synthesize_top_down(timeframes)
    if market == "index":
        # Same inheritance-chain reasoning as every downstream check --
        # this is built entirely from checks that are themselves already
        # downgraded (or never-downgraded) for index scope; downgrading
        # here too keeps the confidence flag honest at the symbol level.
        top_down_summary = _downgrade_confidence(top_down_summary)
    return {"symbol": name, "timeframes": timeframes, "top_down_summary": top_down_summary}
