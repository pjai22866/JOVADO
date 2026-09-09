# JOVADO Price Velocity Engine v1

**Method ID:** `jovado-velocity-1.0.0`  
**Status:** Clean-room method contract  
**Decision boundary:** Descriptive market pace only; never an order or trade recommendation.

## Trader question

For each confirmed timeframe, is price moving up, down, or flat; is its volatility-normalized pace
slow, moderate, fast, or extreme; and is that pace accelerating, decelerating, steady, or reversing?

## References checked on 9 September 2026

- TradingView's official ROC guide defines close-to-close percentage rate of change and describes it
  as one part of momentum analysis:
  <https://www.tradingview.com/support/solutions/43000502343-rate-of-change-roc/>
- TradingView's official ATR% guide explains that ATR incorporates gaps and that ATR divided by price
  allows volatility to be viewed relative to an instrument's price:
  <https://www.tradingview.com/support/solutions/43000734653-how-are-adr-and-atr-calculated/>
- TradingView's official KAMA guide defines Efficiency Ratio as net movement divided by total path
  movement, distinguishing directional paths from noisy paths:
  <https://www.tradingview.com/support/solutions/43000773012-kaufman-s-adaptive-moving-average-kama/>

No cited source defines one universal cross-market velocity classifier. The rules below are explicit
JOVADO hypotheses and must be validated on Indian equities.

## Exact inputs and formula contract

- Only confirmed canonical candles produce the official assessment.
- Minimum history is 30 confirmed candles: enough for Wilder ATR14 plus current/prior 10-bar windows.
- `ATR velocity per bar = (close now - close 10 bars ago) / (ATR14 × 10)`.
- Raw `ROC10` is also exposed for human interpretation but does not determine cross-stock pace alone.
- Recent velocity is the final three-bar displacement divided by `ATR14 × 3`.
- Prior velocity is the preceding non-overlapping three-bar displacement divided by `ATR14 × 3`.
- `Acceleration = recent velocity - prior velocity`.
- Ten-bar path efficiency uses Kaufman's net-change/total-change ratio on closing prices.

ATR is directionless normalization, not a prediction. A zero ATR produces flat/stalled output rather
than division by zero.

## Deterministic categorical rules

Direction uses 10-bar ATR velocity:

- at least +0.05 ATR/bar: `UP`
- at most -0.05 ATR/bar: `DOWN`
- otherwise: `FLAT`

Pace uses absolute ATR velocity:

- below 0.05: `STALLED`
- 0.05 to below 0.15: `SLOW`
- 0.15 to below 0.35: `MODERATE`
- 0.35 to below 0.70: `FAST`
- 0.70 or above: `EXTREME`

Change state compares recent and prior three-bar velocity with a 0.05 ATR/bar tolerance:

- opposite non-flat signs: `REVERSING`
- same direction and absolute recent pace exceeds prior by tolerance: `ACCELERATING`
- same direction and absolute recent pace trails prior by tolerance: `DECELERATING`
- otherwise: `STEADY`

Path quality is `EFFICIENT` at efficiency ratio at least 0.65, `CHOPPY` at at most 0.25, and `MIXED`
between them. Every numerical boundary is a versioned JOVADO v1 hypothesis.

## Developing candle policy

The open candle exposes only observed displacement from the last confirmed close in ATR plus its
completion ratio and direction. It is labelled `decision_eligible=false`. JOVADO does not divide an
early partial move by tiny elapsed time, because that would exaggerate projected speed.

## No blended score and limitations

The output contains no weighted score or confidence number. Velocity does not establish support,
structure, liquidity, entry, stop, target, or continuation probability. Gap/shock flags and volume
confirmation remain separate evidence for later modules. Walk-forward and shadow validation are
required before alerts.

