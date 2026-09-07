# Quantora level audit and JOVADO native levels v1

Date: 2026-09-04

## Why two engines are visible

Quantora code remains unchanged as a compatibility baseline so JOVADO can prove migration parity. It is not the final JOVADO decision authority. The new `jovado-levels-1.0.0` engine is implemented separately and can be tested/versioned without rewriting the legacy evidence.

## Quantora audit

### Sound foundations

- Uses closed, confirmed fractal swings and waits for the right-side confirmation bars.
- Requires a close beyond a swing for BOS/CHoCH; a wick-only breach is handled separately as liquidity.
- Collapses consecutive same-side swings before structure classification.
- Edge-triggers BOS/CHoCH so one crossing does not fire on every later candle.
- Liquidity sweeps require a wick through a live swing, a close back through the level, and follow-through within five closed candles.
- S/R reaction history distinguishes rejections, held breaks and failed breaks.
- Higher-timeframe confluence and ATR-adaptive tolerances are present.

### Limits that prevent professional ranking

- S/R candidates come from high/low extrema of fixed lookback windows anchored at the current bar. `n_windows` therefore measures agreement among lookback lengths, not independent market reactions.
- The clustering is adjacent-price single linkage, so a chain of individually close prices can create a wider zone than the first and last prices alone justify.
- A zone's headline strength is mainly `n_windows`; recency, volume response, rejection magnitude, role flip, order-block overlap and repeated-break penalties are not combined into a single comparable score.
- Nearest level and strongest displayed level are ranked by different rules, which can make the UI hard to explain.
- Support/resistance is assigned from which side of current price a physical level sits on; explicit historical role-flip strength is not ranked.
- Market structure is deterministic and non-repainting, but its fixed three-bar fractal scale is only one structural resolution. It is not a full internal/swing/external hierarchy.
- Liquidity detection is logically sound for its defined model, but only the latest event per side is surfaced and equal-pool tolerance inherits the relatively broad S/R band.

Conclusion: Quantora is useful compatibility evidence, but its S/R `n_windows` value alone is not sufficient to call one zone the strongest actionable support or resistance.

## JOVADO native model

`jovado-levels-1.0.0` uses only closed candles and:

1. extracts confirmed swing highs/lows independently on M/W/D/1H/15m;
2. clusters physical prices against a weighted centroid rather than the last adjacent point;
3. scores unique timeframe confluence (M=5, W=4, D=3, 1H=2, 15m=1);
4. scores touch count, ATR-normalized rejection quality, recency and volume response;
5. adds order-block overlap as structure confluence;
6. penalizes held breaks and excessive repeated tests;
7. identifies current role and explicit role flips;
8. returns strongest, nearest and practical decision zones separately.

The UI draws the practical support/resistance bands on the chart and lists the strongest three zones on each side with a 0–100 score and evidence. These remain reaction zones, not automatic orders.

## RELIANCE live cross-check

Using Upstox closed candles through 2026-09-04 15:30 IST:

- Current price: ₹1322.00.
- Practical buy-reaction/support area: ₹1302.00–₹1311.60, strength 66/100, five-timeframe confluence.
- Bullish invalidation reference: ₹1297.00.
- Practical sell/supply area: ₹1340.64–₹1346.15, strength 69/100, four-timeframe confluence.
- Breakout acceptance reference: ₹1349.15.
- Current location: between the two decision zones.

The broader system still returns `WAIT` because the top-down state is only `PULLBACK_WATCH` and delivery, benchmark/sector relative strength, F&O context and seasonality are not present in this run.

## Remaining validation

The v1 score is deterministic and test-covered, but `VERY_STRONG`/`STRONG` thresholds still require golden manual labels and forward outcome measurement across multiple market regimes. Until that validation is complete, scores explain relative strength inside JOVADO; they do not claim predictive certainty.
