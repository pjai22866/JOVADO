# JOVADO Support/Resistance Engine v3

**Method ID:** `jovado-support-resistance-3.2.0`
**Status:** Approved clean-room contract  
**Decision boundary:** Level evidence only; never an entry, stop, target, or order.

## Purpose

Build an auditable Monthly, Weekly, Daily, 1H and 15m horizontal level map from the confirmed
Market Structure Engine. Every timeframe retains its own candle and swing provenance. The engine
separates the nearest level, structurally strongest level and nearest higher-timeframe major level
without an opaque score.

## References checked

- CME identifies previous highs/lows, key prices, moving averages and trendlines as common support
  and resistance references; it also describes levels as zones and the support/resistance role-flip
  principle: <https://www.cmegroup.com/education/courses/technical-analysis/support-and-resistance>
- TradingView's confirmed Pivot High/Low and Zig Zag documentation supports confirmed pivots,
  multiple structural resolutions and filtering minor fluctuations:
  <https://www.tradingview.com/support/solutions/43000589195-pivot-points-high-low/> and
  <https://www.tradingview.com/support/solutions/43000591664-zig-zag/>
- IG's education material describes plotting higher-timeframe levels on a lower-timeframe chart and
  treating close higher/lower timeframe prices as confluence:
  <https://www.ig.com/sg/trading-strategies/support-and-resistance-levels-explained-181219>
- Fidelity documents support/resistance role reversal:
  <https://www.fidelity.com/learning-center/trading-investing/technical-analysis/support-and-resistance?print=true-0>
- StockCharts documents Volume-by-Price as a distinct technique. JOVADO v3 does not claim to create
  a true volume profile from ordinary candle volume; it records only the relative volume attached
  to an observed reaction:
  <https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/volume-by-price>

The `0.35 ATR14` same-side clustering distance and reaction thresholds do not have one binding
market standard. They are explicit versioned JOVADO hypotheses and must be walk-forward validated.

## Inputs and finality

- Input is one immutable `CanonicalMarketSnapshot` and its matching
  `jovado-market-structure-1.0.0` report.
- Official zones, reactions, breaks and role flips use confirmed candles only.
- A developing candle produces a non-decision live probe only.
- Missing or insufficient timeframe history is preserved. No higher-timeframe level is invented.
- Internal swings whose ATR is not warmed are excluded instead of receiving a guessed volatility.

## Candidate sources

1. confirmed External/Major swings;
2. confirmed Internal swings not already represented by the corresponding External swing; and
3. the latest completed Monthly, Weekly and Daily period high/low as tactical references.

External Monthly, Weekly and Daily sources are `HTF_MAJOR`. External 1H/15m sources are
`TIMEFRAME_MAJOR`. Internal and prior-period-only sources are `TACTICAL`.

Moving averages, trendlines, order blocks and round numbers do not create a static zone. The nearest
round number is optional metadata only. Dynamic EMA/trendline evidence belongs to later setup logic.

## Zone construction

Each candidate starts from its own confirmed swing candle — not from a fixed percentage of price:

- a **support** uses the swing-low wick through the lower edge of that candle body; and
- a **resistance** uses the upper edge of that candle body through the swing-high wick.

Candidates can cluster only with the **same swing side** (low with low, high with high) when their
complete price span is within `0.35 ATR14`. The final zone is the actual union of those source
candle reaction areas. There is no timeframe-based minimum width, price-percentage expansion or
width cap. A narrow zone is therefore a genuinely narrow reaction candle; a broad zone comes from
the real swing/reaction geometry.

The latest completed period is never called a prior-period reference. Monthly, Weekly and Daily
prior-period high/low sources use the preceding completed candle. This keeps a current candle from
manufacturing a new structural level.
- An External swing and its originating Internal swing are counted once, not twice.

## Multi-timeframe confluence

Original timeframe zones remain independent. A separate confluence group links same-role zones
whose bands overlap or whose centers are within 0.35% of price. A group requires at least two unique
timeframes and retains every member zone ID. Confluence never changes a source timeframe or creates
a synthetic swing.

## Independent reactions

Consecutive candles touching a zone form one interaction episode. A later episode is eligible only
after price first departs by at least `0.75 ATR`. Each reaction records:

- entry and resolution candle IDs, indexes and timestamps;
- role at test;
- maximum favorable excursion in ATR;
- adverse penetration in ATR;
- bars to valid departure;
- volume relative to the preceding available 20-candle average;
- wick and confirmed-close invalidation facts.

Within the touch candle plus five following candles:

- `STRONG_REACTION`: favorable excursion at least `1.50 ATR`;
- `VALID_REACTION`: favorable excursion at least `0.75 ATR`;
- `WEAK_REACTION`: less than `0.75 ATR` without a confirmed failure;
- `FAILED_REACTION`: close beyond the zone plus `0.15 ATR`; and
- `WICK_SWEEP_RECLAIM`: wick beyond that boundary but close back inside it.

Volume is evidence attached to the event, not proof of buying or selling and not a requirement for a
zone to exist.

## Lifecycle and role flips

- `FRESH`: no qualifying revisit;
- `TESTING`: latest confirmed close is inside the zone;
- `HELD`: one independent valid/strong/reclaim reaction;
- `ESTABLISHED`: two or more such reactions;
- `WEAKENING`: shrinking reaction magnitude, compressed retest spacing, repeated recent closes
  inside the zone, or two latest weak reactions;
- `BREAK_PENDING`: developing candle has crossed the buffered boundary;
- `BROKEN`: the zone's own timeframe has just closed beyond the buffered boundary;
- `ROLE_FLIP_PENDING`: confirmed break occurred but opposite-side retest has not held;
- `FLIPPED_SUPPORT` / `FLIPPED_RESISTANCE`: a later opposite-side retest produced a valid, strong
  or wick-reclaim reaction; and
- `RETIRED`: repeated structural failures make the zone unsuitable for active selection.

A Monthly zone is not permanently broken by a 15m close. Each zone uses its source timeframe close.

## Selection without scoring

The report-wide selection returns nearest support/resistance, structurally strongest support/resistance,
nearest HTF major support/resistance and zones currently under test. In addition, **each timeframe**
returns four explicit references: nearest support/resistance for execution proximity, and the next
distinct major support/resistance for structure. The UI must show their live state (`testing`, `near`,
`wick probe`, `pending close`, or distance away) rather than treating a nearby level as an error.
Structural ordering is deterministic:

1. `HTF_MAJOR`, then `TIMEFRAME_MAJOR`, then `TACTICAL`;
2. more unique confluence timeframes;
3. lifecycle (`ESTABLISHED`, flipped, `HELD`, `TESTING`, `FRESH`, pending, weakening);
4. more independently recorded valid/strong/reclaim reactions;
5. higher source timeframe; and
6. distance only as the final tie-breaker.

There is no strength score, confidence percentage or blended trade recommendation.

## API

`POST /api/v1/research-v2/support-resistance` accepts only a canonical frozen snapshot. It performs
no provider fetch, database write or order action.

## Promotion gates

The engine remains evidence-only until frozen-chart review, boundary tests, golden hand-labelled
examples, walk-forward validation and live shadow comparison are complete. The later Pullback Setup
Engine may consume these zones, but this module must never authorize a trade itself.
