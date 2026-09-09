# JOVADO Trend Analyzer v1

**Method ID:** `jovado-trend-1.1.0`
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
- Every timeframe is evaluated independently. Missing Monthly data cannot suppress otherwise valid Weekly, Daily, 1H, or 15m assessments.
- Fewer than 28 confirmed candles produce `INSUFFICIENT_DATA`; they are never converted to a neutral trend.
- From 28 through 54 candles the engine uses only warmed-up evidence, labels directional results `PROVISIONAL_BULLISH`/`PROVISIONAL_BEARISH`, and caps confidence at 60.
- At 55 candles EMA20/50 and both five-bar slopes are available, so the timeframe enters `STANDARD` history. At 200 candles it enters `LONG_HISTORY` and adds EMA200 context.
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

When early history cannot warm up EMA50, its slope, or the full EMA20-persistence window, that factor is omitted rather than treated as neutral. The raw contribution is normalized by the maximum weight of only the available factors, and the missing factors are named in `quality_flags`.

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

Every timeframe remains visible, while the overall bias uses the highest available pair of established—not provisional—trends:

1. Monthly + Weekly → `FULL_HTF`
2. Weekly + Daily → `WEEKLY_LED`
3. Daily + 1H → `DAILY_LED`
4. 1H + 15m → `INTRADAY_ONLY`

The report names its anchor and confirmation timeframe, so a Weekly-led or intraday-only conclusion can never look like a full Monthly/Weekly conclusion. Opposite established directions return `MIXED`. Display weighting remains M 30%, W 30%, D 25%, 1H 10%, and 15m 5%, with coverage exposed explicitly.

When Monthly and Weekly are both bullish and Daily/1H pulls back, the report says `HTF_BULLISH_LOWER_PULLBACK`. This is a context match for the user's preferred style, not permission to buy. Support, liquidity sweep, candle close, invalidation, and risk engines must later approve the setup.

## Deliberate exclusions

- Swing points, HH/HL, LH/LL, BOS, and CHOCH belong to the separate Market Structure Engine.
- Support/resistance belongs to the Levels Engine.
- RSI/MACD are not added to the core score because they reuse price/moving-average information and would overweight correlated evidence. RSI remains a chart and later confirmation input.
- Volume/delivery, liquidity sweeps, order blocks, seasonality, F&O, entries, stops, targets, and Telegram signals remain separate engines.

## Limitations and promotion path

The method can lag fast reversals, moving-average signals can whipsaw in ranges, ADX measures strength rather than direction, and all thresholds require walk-forward evaluation on Indian equities. v1 must pass contract/formula/synthetic tests now, then frozen-symbol chart review and out-of-sample validation before it can contribute to Trade Readiness or Telegram alerts.
