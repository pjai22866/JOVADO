# JOVADO Order Block and FVG Engines v1

**Method IDs:** `jovado-fvg-1.0.0`, `jovado-order-blocks-1.0.0`  
**Status:** Clean-room evidence contracts  
**Decision boundary:** Descriptive only; no block, gap, retest, or breaker authorizes a trade.

## Research conclusion

Practitioner implementations agree broadly on an opposing candle before displacement and a later
structure break, but disagree on candle versus candle-series origins, body versus wick boundaries,
whether FVG is mandatory, and whether mitigation means first touch, midpoint, or invalidation.
JOVADO therefore exposes those facts separately instead of hiding them in a score.

References checked:

- ICT's official 2022 Mentorship Episode 18 presents additional Order Block theory:
  <https://www.youtube.com/watch?v=eai0nHhAC8w>
- A widely used open-source TradingView implementation links blocks to BOS and tracks confirmed
  retests and close-through removal:
  <https://www.tradingview.com/script/GecN34Qq-Order-Blocks/>
- TradingView community source descriptions show the common last-opposite-candle, confirmed swing
  break, three-candle FVG, ATR filter, and explicit fill-state approach:
  <https://in.tradingview.com/scripts/orderblock/?script_access=all&script_type=indicators&sort=recent>
- LuxAlgo documents close, wick, and average mitigation as distinct choices, confirming that the
  term is not universal:
  <https://docs.luxalgo.com/platform/algos/price-action-concepts/order-blocks>
- Fidelity distinguishes false breakouts from failed breakouts/traps:
  <https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/learning-center/Idenitfying-Chart-Patterns.pdf>
- CME's actual liquidity methodology uses time-stamped limit-order-book messages. JOVADO OHLCV
  cannot prove hidden institutional orders:
  <https://www.cmegroup.com/education/articles-and-reports/understanding-the-cme-liquidity-tool-methodology>

No binding industry standard or verified universal win rate exists for ICT-style blocks/FVGs. The
thresholds below are versioned JOVADO hypotheses requiring frozen-chart and walk-forward validation.

## Independent timeframe rule

Monthly, Weekly, Daily, 1H, and 15m are calculated independently from their own confirmed candles
and their own Market Structure events. A 15m close cannot create, validate, or invalidate a Weekly
block. Cross-timeframe overlap may be linked later as context, never rewritten as one synthetic zone.

## FVG contract

- Bullish: candle 3 low is above candle 1 high.
- Bearish: candle 3 high is below candle 1 low.
- Width must be at least `0.10 ATR14`.
- A raw FVG becomes `DISPLACEMENT_QUALIFIED` when the middle candle is at least `1.00 ATR` in range
  and its body is at least 60% of its range.
- Original boundaries, midpoint, source candle IDs/indexes, ATR width, body ratio, exact touch/fill
  dates, and fill ratio remain immutable evidence.
- Lifecycle is `OPEN`, `TOUCHED`, `PARTIAL`, `MIDPOINT_REACHED`, `FILLED`,
  `INVERSION_PENDING`, or `INVERTED`.
- Inversion first requires a confirmed close through the far boundary plus `0.10 ATR`, then an
  opposite-side retest/close. A developing candle can only emit a non-decision preview.

## Order Block origin and confirmation

For each confirmed Internal or External BOS/CHOCH:

1. Search no more than five preceding confirmed candles for the last opposing candle.
2. Preserve up to three consecutive opposing candles as the origin cluster; the final opposing
   candle is the primary plotted block.
3. Reuse the Market Structure Engine's buffered confirmed break: bullish close above the previous
   eligible swing high plus `0.10 ATR`, or bearish close below the swing low minus `0.10 ATR`.
4. The source event, broken swing, required close, actual close, origin candle, and confirmation
   candle are retained by stable ID.

The full wick range is the conservative zone. Body range, proximal body edge, midpoint, distal wick,
and exact close invalidation are also exposed. Invalidation is a confirmed close beyond the distal
edge plus `0.15 ATR`; a wick alone does not invalidate the block.

## Displacement and contextual validation

Displacement requires all of:

- at least `1.00 ATR` net move from the proximal edge to the structure-break close;
- at least 60% close-path efficiency; and
- bullish close in the upper 25% or bearish close in the lower 25% of the break candle.

Labels are facts, not grades: `STRUCTURE_CONFIRMED`, `DISPLACEMENT_CONFIRMED`, `FVG_BACKED`,
`LIQUIDITY_BACKED`, or `FVG_AND_LIQUIDITY_BACKED`. FVG backing requires a same-direction qualified
FVG inside the origin-to-break sequence. Liquidity backing requires a same-direction reclaimed or
follow-through sweep in that sequence; an accepted breakdown is not mislabelled as sweep backing.

## Genuine, false, and internal movement

- `FALSE_BREAK`: close returns through the broken swing within three confirmed candles.
- `STALLED_BREAK`: displacement or at least `0.75 ATR` five-bar follow-through is absent.
- `INTERNAL_RETRACEMENT`: the validated event belongs only to Internal structure.
- `GENUINE_CONTINUATION`: External structure, displacement, no immediate false break, and at least
  `0.75 ATR` follow-through all exist.

These are deterministic price-action descriptions, not forecasts.

## Retest effectiveness and lifecycle

JOVADO avoids the ambiguous word “mitigated.” Lifecycle is `FRESH`, `TOUCHED`,
`MIDPOINT_REACHED`, `WEAK_REACTION`, `VALID_REACTION`, `STRONG_REACTION`, `INVALIDATED`,
`ROLE_FLIPPED`, or `STRICT_BREAKER`.

The first post-confirmation retest records exact fill and five-bar favorable excursion. `VALID` is
at least `0.75 ATR`; `STRONG` is at least `1.50 ATR`. A failed block becomes an ordinary role flip
only after an opposite confirmed structure event. `STRICT_BREAKER` additionally requires a matching
reclaimed liquidity raid before that opposite break.

## APIs and promotion gates

- `POST /api/v1/research-v2/fair-value-gaps`
- `POST /api/v1/research-v2/order-blocks`

Both accept only an immutable canonical snapshot, perform no provider/database/order action, preserve
partial/new-listing coverage, and return `trade_authorization=false`. Promotion into Trade Readiness
or Telegram requires hand-labelled fixtures, boundary review, walk-forward testing, and live shadow
comparison.
