# JOVADO RSI and Momentum Engine v1

**Method ID:** `jovado-rsi-momentum-1.0.0`  
**Status:** Clean-room method contract  
**Decision boundary:** Descriptive confirmation only; never an entry, exit, stop, target, or order.

## Trader question

For each confirmed Monthly, Weekly, Daily, 1H, and 15m history:

1. Is RSI under bearish control, in the 40–60 transition band, or under bullish control?
2. Is RSI rising, falling, or flat, and did it just reclaim or lose 40/60?
3. Is price momentum expanding, fading, or recovering?
4. Is the RSI path a smooth wave, hard wave, isolated spike, choppy wave, or mixed wave?
5. What would the still-open candle imply without allowing it to change the confirmed verdict?

## References checked on 9 September 2026

- TradingView's official RSI reference documents Wilder's RSI formula, Wilder/RMA smoothing, the
  0–100 range, and the fact that RSI measures both speed and magnitude of directional movement:
  <https://www.tradingview.com/support/solutions/43000502338-relative-strength-index-rsi/>
- TradingView's official KAMA reference documents Kaufman's Efficiency Ratio as absolute net change
  divided by total bar-to-bar absolute change; values near one are directional/efficient and values
  near zero are choppy/inefficient:
  <https://www.tradingview.com/support/solutions/43000773012-kaufman-s-adaptive-moving-average-kama/>
- TradingView's official ROC reference documents price rate-of-change as current close versus an
  earlier close and warns against treating ROC as a standalone signal:
  <https://www.tradingview.com/support/solutions/43000502343-rate-of-change-roc/>

The terms `SMOOTH_WAVE`, `HARD_WAVE`, and `SPIKE` are not standardized RSI classifications. Their
rules below are explicit JOVADO hypotheses requested for this workflow.

## Exact input and finality policy

- Input is one immutable `CanonicalMarketSnapshot`.
- Every official verdict uses `confirmed_candles` only.
- RSI14 requires 15 closes for the first Wilder-smoothed value.
- Official assessment requires at least 25 confirmed candles so the final 10 RSI values are fully
  available for wave characterization.
- Missing/stale/invalid timeframes remain explicitly unavailable.
- An optional developing candle produces a separate preview with `decision_eligible=false`; it can
  never rewrite the confirmed assessment.
- Each timeframe is independent. Missing Monthly history cannot suppress lower-timeframe output.

## Formula contract

### RSI14

For close-to-close changes, gains are positive changes and losses are absolute negative changes.
The first average gain/loss is the 14-change arithmetic mean. Later values use Wilder recursion:

`next average = ((previous average × 13) + current value) / 14`

`RS = average gain / average loss` and `RSI = 100 - 100 / (1 + RS)`.

Zero average loss produces RSI 100; zero average gain and zero average loss produce RSI 50.

### User-selected 40–60 regime

- RSI above 60: `BULLISH_CONTROL`
- RSI from 40 through 60 inclusive: `TRANSITION`
- RSI below 40: `BEARISH_CONTROL`

The previous confirmed RSI and current confirmed RSI produce exact boundary events:
`RECLAIMED_40`, `LOST_40`, `RECLAIMED_60`, `LOST_60`, or `NONE`.

RSI direction uses the three-bar RSI change. At least +1 RSI point is `RISING`, at most -1 is
`FALLING`, otherwise `FLAT`. These one-point boundaries are JOVADO hypotheses.

### Price momentum

`ROC10 = ((close now - close 10 bars ago) / close 10 bars ago) × 100`.

Current ROC10 is compared with ROC10 three bars ago:

- positive and rising by at least 0.25 percentage point: `POSITIVE_EXPANDING`
- positive and falling by at least 0.25: `POSITIVE_FADING`
- negative and becoming more negative by at least 0.25: `NEGATIVE_EXPANDING`
- negative and recovering by at least 0.25: `NEGATIVE_RECOVERING`
- absolute ROC below 0.10: `FLAT`
- otherwise: `STEADY`

The 0.25 and 0.10 boundaries are versioned JOVADO hypotheses.

## RSI wave-character contract

The final 10 confirmed RSI observations form the path. Let each `step` be the bar-to-bar RSI change.

- `net change = final RSI - first RSI`
- `total variation = sum(abs(step))`
- `efficiency ratio = abs(net change) / total variation`, or zero when variation is zero
- `maximum step = max(abs(step))`
- `spike share = maximum step / total variation`
- `reversal count` counts sign changes between meaningful steps of at least 0.5 RSI point

Classification is ordered and deterministic:

1. `FLAT_WAVE`: total variation is below 2 RSI points and net change is below 1 point.
2. `SPIKE`: maximum step is at least 8 RSI points and spike share is at least 0.45.
3. `SMOOTH_WAVE`: efficiency ratio is at least 0.65 with at most two reversals.
4. `CHOPPY_WAVE`: efficiency ratio is at most 0.25 or there are at least five reversals.
5. `HARD_WAVE`: average absolute step is at least 2.5 RSI points or maximum step is at least 5.
6. Otherwise `MIXED_WAVE`.

Wave direction is `UP`, `DOWN`, or `FLAT` using a two-RSI-point net-change boundary. All wave
thresholds are JOVADO v1 hypotheses, not universal trading standards.

## No blended score

The engine exposes raw RSI, ROC, path statistics, categorical states, and exact reasons. It has no
weighted score, confidence score, pass percentage, or trade-readiness number. Contradictory evidence
stays visible for the later Decision Maker rather than being averaged away.

## Limitations and promotion

- Smoothness does not imply profitability; a smooth bearish wave is still bearish.
- A spike can continue and is not automatically reversal evidence.
- RSI divergence requires confirmed price/RSI swing points and belongs after the Structure Engine.
- RSI crossing 40/60 is context, not permission to trade.
- Frozen-symbol review, walk-forward validation, and shadow mode are required before Telegram use.
