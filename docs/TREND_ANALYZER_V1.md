# JOVADO Trend Analyzer v1

**Method ID:** `jovado-trend-1.0.0`  
**Status:** Clean-room implementation  
**Decision boundary:** Descriptive trend context only; never an entry, stop, target, or order authorization.

## Trader question

For each confirmed Monthly, Weekly, Daily, 1 Hour, and 15 Minute history:

1. Is direction bullish, bearish, sideways, or transitional?
2. Is trend strength absent, developing, or established?
3. Is price extending with the trend, pulling back inside it, or presenting reversal risk?
4. Do Monthly and Weekly agree, and are Daily/1H in alignment or pullback?
5. What is the still-open candle doing without allowing it to rewrite the confirmed answer?

## References checked on 8 September 2026

- Fidelity's trend guide defines an uptrend through rising peaks/troughs, a downtrend through falling peaks/troughs, and consolidation through sideways movement. It also warns that a trend-line break is a warning requiring other confirmation: <https://www.fidelity.com/learning-center/trading-investing/technical-analysis/basic-concepts-trend>
- CME describes moving averages as a common starting point for price analysis and documents price-versus-average, fast/slow crossovers, and 20/50/200-period use: <https://www.cmegroup.com/education/courses/technical-analysis/understanding-moving-averages>
- Fidelity documents Wilder DMI/ADX, including ADX below 20 as typically trendless and ADX above 25 as typically strong: <https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/DMI>
- Moskowitz, Ooi, and Pedersen document time-series momentum across 58 liquid futures/forward markets: <https://www.aqr.com/Insights/Research/Journal-Article/Time-Series-Momentum>
- J.P. Morgan's published cross-asset research compares return, price-versus-moving-average, moving-average crossover, gain-to-pain, MACD, breakout, and other trend definitions. JOVADO uses this as evidence that robust professional systems compare multiple horizon definitions rather than treating one indicator as truth: <https://www.cmegroup.com/content/dam/cmegroup/education/files/jpm-momentum-strategies-2015-04-15-1681565.pdf>

These references support the selected evidence families, not profitability and not the JOVADO weights below.

## Exact input and candle policy

- Input is one immutable `CanonicalMarketSnapshot`.
- Every official timeframe verdict uses `confirmed_candles` only.
- The optional `developing_candle` becomes a separate `DevelopingTrendPulse` with `decision_eligible=false`.
- Each timeframe requires at least 60 confirmed candles. Fewer candles produce `INSUFFICIENT_DATA`; they are never converted to a neutral trend.
- EMA200 is optional context and is deliberately not scored, allowing newer listings to receive a core trend result without silently replacing the long-history metric.
- Missing/stale/unavailable input preserves an explicit unavailable reason.

## Formula contract

For every timeframe independently:

1. EMA20 and EMA50 use `alpha = 2 / (period + 1)` and an initial period-SMA seed.
2. ATR14 uses True Range and Wilder recursive averaging.
3. `EMA slope ATR = (EMA now - EMA five bars ago) / ATR14`.
4. DMI/ADX14 uses Wilder-smoothed True Range, +DM, -DM, DX, and ADX.
5. `20-bar momentum ATR = (Close now - Close 20 bars ago) / ATR14`.
6. EMA20 persistence is the fraction of the final 20 confirmed closes above their contemporaneous EMA20.

Direction contributions total at most 100 absolute points:

| Evidence | Maximum absolute contribution |
|---|---:|
| Close versus EMA20 | 15 |
| EMA20 versus EMA50 | 20 |
| EMA20 five-bar ATR-normalized slope | 15 |
| EMA50 five-bar ATR-normalized slope | 10 |
| +DI versus -DI | 20 |
| 20-bar ATR-normalized displacement | 15 |
| Final-20 EMA20 persistence | 5 |

Continuous factors are clipped at full score: 0.50 ATR slope, 20 DMI points, and 3 ATR momentum displacement. These weights and clipping values are explicitly **JOVADO v1 hypotheses**, not industry standards.

## Deterministic classification

- ADX below 20: `NO_TREND`; `SIDEWAYS` below 60 absolute direction points, otherwise `TRANSITION` for unusually coherent early movement.
- ADX from 20 through below 25: `DEVELOPING`; 20 or fewer absolute direction points remain `SIDEWAYS`, otherwise `TRANSITION`.
- ADX at least 25 plus direction score at least +40: `BULLISH`.
- ADX at least 25 plus direction score at most -40: `BEARISH`.
- In-between evidence becomes `SIDEWAYS` or `TRANSITION`, never forced bullish/bearish.

Phase is descriptive:

- Bullish above EMA20 or bearish below EMA20: `IMPULSE`.
- Established bullish between EMA20 and EMA50, or established bearish between EMA20 and EMA50: `PULLBACK`.
- Established trend crossing beyond EMA50 against its direction: `REVERSAL_RISK`.
- Sideways: `CONSOLIDATION`.
- Coherent but not established: `EMERGING`.

## Multi-timeframe contract

Monthly and Weekly are the higher-timeframe anchors. Daily, 1H, and 15m refine context; they do not overrule an agreed Monthly/Weekly trend. Display weighting is M 30%, W 30%, D 25%, 1H 10%, and 15m 5%, with coverage exposed explicitly. If either Monthly or Weekly is unavailable/insufficient, the overall bias is `INSUFFICIENT_DATA` even when every lower timeframe points in one direction. A directional overall bias is emitted only when Monthly and Weekly are both established and aligned.

When Monthly and Weekly are both bullish and Daily/1H pulls back, the report says `HTF_BULLISH_LOWER_PULLBACK`. This is a context match for the user's preferred style, not permission to buy. Support, liquidity sweep, candle close, invalidation, and risk engines must later approve the setup.

## Deliberate exclusions

- Swing points, HH/HL, LH/LL, BOS, and CHOCH belong to the separate Market Structure Engine.
- Support/resistance belongs to the Levels Engine.
- RSI/MACD are not added to the core score because they reuse price/moving-average information and would overweight correlated evidence. RSI remains a chart and later confirmation input.
- Volume/delivery, liquidity sweeps, order blocks, seasonality, F&O, entries, stops, targets, and Telegram signals remain separate engines.

## Limitations and promotion path

The method can lag fast reversals, moving-average signals can whipsaw in ranges, ADX measures strength rather than direction, and all thresholds require walk-forward evaluation on Indian equities. v1 must pass contract/formula/synthetic tests now, then frozen-symbol chart review and out-of-sample validation before it can contribute to Trade Readiness or Telegram alerts.
