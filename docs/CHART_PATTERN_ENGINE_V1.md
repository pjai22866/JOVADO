# JOVADO Chart Pattern Engine v1

## Purpose

This engine adds auditable **classical chart-pattern evidence** to the canonical research report. It does not create an order, score a stock, or authorize a trade. A pattern may be used later by a setup family only after that setup's existing structure, location, candle, risk and confirmation gates pass.

## Pattern families

- Double top and double bottom
- Rising wedge and falling wedge
- Ascending, descending and symmetrical triangles
- Rectangle/range
- Bull/bear flags and bull/bear pennants
- Cup with handle

The first release intentionally excludes visual FVG overlays, harmonic patterns and unconfirmed/subjective shapes. Those can be reviewed separately after this core evidence has been observed on live and historical examples.

## Data and geometry rules

1. Only **confirmed candles** are used. The developing candle can never confirm or invalidate a pattern.
2. Patterns are derived from JOVADO market-structure swing points from the same canonical snapshot. External swings are preferred; internal swings are used only when there are too few external swings, and this is disclosed in `quality_flags`.
3. Equality, boundary buffers, slopes and convergence are ATR-relative. The engine does not rely on a fixed rupee or percentage range across all timeframes.
4. A double pattern needs two equal swing extremes within the configured ATR tolerance and an opposite middle swing that acts as the neckline.
5. Lines for wedges, triangles and ranges are fitted from the latest confirmed swing highs and lows. The detector exposes the boundary, not a hidden approximation.

## State contract

- `FORMING`: the geometry exists but no confirmed close has crossed the relevant boundary.
- `CONFIRMED`: a confirmed close crossed the buffered breakout/breakdown boundary.
- `INVALIDATED`: a directional pattern closed through its opposite invalidation boundary before confirmation.

For every detected pattern the report provides `breakout_above`, `breakdown_below`, an optional `invalidation_level`, and a measured-move projection. The projection is a structural reference only; it must still be checked against the next valid support/resistance level and risk plan.

## Live-candle contract

The pattern geometry is built from confirmed swings. This avoids a new intra-candle high/low being mistakenly treated as a completed swing. Once a mature `FORMING` pattern exists, the in-progress candle is monitored independently through `developing_preview`:

- `PROBING_BREAKOUT` / `PROBING_BREAKDOWN`: the live wick touched a boundary.
- `BREAKOUT_CLOSE_PENDING` / `BREAKDOWN_CLOSE_PENDING`: the live price is beyond a boundary, but the candle has not closed.
- `INVALIDATION_CLOSE_PENDING`: the live price is beyond the opposite invalidation boundary, but the candle has not closed.

When that timeframe candle closes, the snapshot is refreshed and the same pattern is recalculated as `CONFIRMED`, remains `FORMING`, or becomes `INVALIDATED`. A 15m pattern therefore updates during each 15-minute candle and finalizes at that candle's close; Daily finalizes at the exchange close; Weekly and Monthly keep forming throughout their current exchange period and finalize only at the final weekly/monthly trading close.

## UI contract

The primary pattern appears inside the existing expandable evidence area of each Monthly, Weekly, Daily, 1H and 15m card. This keeps the top-level decision view concise while retaining the actual boundaries and state for review.

## Verification before strategy use

Before a pattern can become a setup condition, validate it over saved canonical snapshots and live closed candles for:

- breakout close followed by acceptance or retest,
- room to the next major support/resistance,
- trend and multi-timeframe alignment,
- liquidity sweep / candle confirmation where the setup requires it,
- stop location and risk-to-reward.

Any later strategy integration must consume this report by ID from the same canonical snapshot.
