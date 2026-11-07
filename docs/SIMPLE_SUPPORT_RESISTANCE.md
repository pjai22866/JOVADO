# Simple support and resistance — closing-zones-1.0

Implemented 2026-11-05. Managed daily-app activation verified after launcher update on 2026-11-05.

Conceptual source: https://www.babypips.com/learn/forex/support-and-resistance

This is an implementation of the lesson's repeated closing-price turning-point / zone / break-and-retest concepts, not an official BabyPips indicator or an exact discretionary chart reproduction. BabyPips does not specify numerical pivot lengths or tolerances. No profitability or guaranteed support/hold claim is made.

## Explicit JOVADO rules

- Use each canonical timeframe's available confirmed candles, chronologically. No new provider calls, invented history, developing-bar pivots or cross-timeframe candle substitution.
- Strict closing-price valleys / peaks: two neighbours on each side for Monthly/Weekly; three for Daily/1H/15m. Flat plateaus deliberately produce no strict pivot. Availability is the right-hand confirmation bar's close, never the origin candle.
- Require two separate same-role pivots. Separation exceeds the pivot radius. First-touch candidates cleared decisively by price are discarded.
- Pair prices within the smaller of their causal tolerances: max(0.35 × trailing 14-bar mean true range, 0.1% of pivot close). This is a simple causal volatility scale, not Wilder ATR.
- Zone bounds enclose the two closes with padding max(0.10 × mean true range at establishment, 0.05% of pivot close). One extreme wick is not a boundary. Bounds and identity freeze at establishment; later touches do not widen the band.
- Break requires confirmed close beyond the whole zone plus frozen 0.15 × mean true range buffer. Wick-only breaches do not flip roles.
- Broken zones are withheld. A later candle must intersect the band, close beyond the buffer on the other side and have a body rejecting away from it before the role changes. No same-bar break/retest.
- Three complete buffered side changes retire a zone. Retired zones do not resurrect; an independently established later pair can form a new zone.
- Backend chooses nearest active support/resistance relative to that timeframe's last confirmed close, with recency as the distance tie-break. Opposing overlapping selections are withheld. Ready history is required; stale/invalid/unavailable frames publish no zones.
- No round-number zones are invented. Psychological levels can be a later optional context feature.

## One display source

`CanonicalResearchReport.simple_support_resistance` is calculated once from the canonical snapshot. `simpleFrame` / `simpleSelectedZones` only project that selection. Cards and shaded chart bands use the same IDs and prices. Lower charts also display the immediately higher timeframe's selected bands with timeframe labels (15m→1H, 1H→Daily, Daily→Weekly, Weekly→Monthly). These are a current zone map extending across the chart, not historical availability markers or a backtest.

Main Trend stock view shows the five simple timeframe cards and chart. Missing qualifying zones say “Not established”; no old-engine fallback. Formula/audit inputs stay out of the main view. Historical reports without the new field request refresh.

Existing structural levels, SMC and paper strategies remain in an explicitly separate collapsed advanced section. They retain their original rules and saved-plan lineage. Simple S/R does not create or rewrite entry/SL/target plans. Index legacy views are unchanged. The old DecisionRibbon's local re-selection is no longer used in the main stock view.

## Verification

- Nine targeted cases: repeated vs single turns, monotonic history, confirmation delay/developing exclusion, wick-only probe, break/later retest, three-cross retirement, stale withholding, frozen historical boundaries and invalidated first-touch exclusion.
- Five frozen provider snapshots × five timeframes: 25 cases and 13,469 immutable-zone prefix comparisons, zero failures. This checks causal implementation, not market profitability or external indicator parity.
- Shared frontend projection verifies exact selected identity and absence of stale/mismatched/legacy fallback.
- Passed 428 backend tests, 13 frontend checks, TypeScript and production build. Preview API returned matching snapshot lineage; TCS cards and Daily/H1 chart bands visually checked. Build source hashes verified before copying to the project build directory. Daily managed-runtime activation complete: source/runtime hashes match, backend/database and frontend healthy, five timeframe API selections valid, Daily/H1 chart bands match cards in the daily app.
