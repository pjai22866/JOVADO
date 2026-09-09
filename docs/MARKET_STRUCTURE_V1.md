# JOVADO Market Structure Engine v1

**Method ID:** `jovado-market-structure-1.0.0`  
**Status:** Clean-room method contract  
**Decision boundary:** Descriptive confirmed structure only; never an entry, stop, target, or order.

## Trader question

For each Monthly, Weekly, Daily, 1H, and 15m candle series independently:

1. Where are the confirmed internal and major/external swing highs and lows?
2. Are successive highs/lows HH, HL, LH, LL, equal high, or equal low?
3. Is that timeframe bullish, bearish, ranging, transitional, or structurally unavailable?
4. Did a confirmed close create bullish/bearish BOS or CHOCH?
5. Which high/low is protected, and what exact close invalidates it?
6. Is the open candle only probing/breaching a level without being eligible to confirm structure?

Daily swings use Daily candles only, 1H swings use 1H candles only, and 15m swings use 15m candles
only. No lower-timeframe pivot is relabelled as a higher-timeframe swing.

## References checked on 9 September 2026

- TradingView's official Zig Zag documentation defines a confirmed pivot high as greater than all
  required left highs and greater than or equal to all required right highs, with the exact inverse
  for pivot lows. It also documents alternating pivots, deviation filtering, projected pivots, and
  the unavoidable lag from right-side confirmation:
  <https://www.tradingview.com/support/solutions/43000591664-zig-zag/>
- TradingView's official Auto Trendlines documentation uses multiple pivot sizes and ATR-distance
  filters to separate small and large structures. This supports separate internal/external layers,
  not JOVADO's exact parameters:
  <https://www.tradingview.com/support/solutions/43000741165-auto-trendlines/>
- TradingView's repainting documentation explains why realtime high/low/close values can change and
  why confirmed-bar conditions trade immediacy for reproducibility:
  <https://www.tradingview.com/pine-script-docs/concepts/repainting/>
- CME educational material describes an uptrend as successive higher highs/higher lows and a
  downtrend as successive lower highs/lower lows:
  <https://www.cmegroup.com/education/files/education_team_booklet.pdf>

BOS, CHOCH, protected levels, equal-high/low tolerance, and ATR buffers do not have one binding
industry definition. Every rule below is an explicit, versioned JOVADO hypothesis.

## Input and finality policy

- Input is one immutable `CanonicalMarketSnapshot`.
- Official swings, relationships, BOS, CHOCH, and structure states use confirmed candles only.
- Minimum timeframe history is 15 confirmed candles. A timeframe may be `READY` while its external
  layer remains `INSUFFICIENT_DATA`; this supports new listings without inventing monthly history.
- Missing/stale/invalid timeframe status is preserved.
- The developing candle produces a separate, non-decision-eligible probe only.
- Every output records timeframe and source candle identity.

## Internal swing contract

Default internal pivot legs are 2 left and 2 right confirmed bars.

- High at index `i`: `high[i]` is strictly greater than each of the two left highs and greater than
  or equal to each of the two right highs.
- Low at index `i`: `low[i]` is strictly lower than each of the two left lows and less than or equal
  to each of the two right lows.
- The pivot occurred at candle `i` but confirms only at candle `i + 2`.
- A rare candle qualifying as both high and low is excluded and explicitly flagged as ambiguous.

The 2/2 setting is a JOVADO v1 hypothesis. It creates the responsive internal layer used later for
entry timing.

## Major/external swing contract

External structure is distilled from confirmed internal pivots:

1. Pivots must alternate high/low.
2. A same-kind pivot replaces the current unconfirmed candidate only when it is more extreme.
3. An opposite pivot confirms the candidate only when the reversal distance is at least 1.5 ATR14.
4. The confirmed external point retains its original candle, while `confirmed_at` is the later
   opposite pivot's confirmation time.
5. The final unconfirmed candidate is exposed separately as `PROJECTED` with
   `decision_eligible=false`; it cannot create BOS/CHOCH.

ATR is taken from the candidate/opposite confirmed context. Pivots without warmed ATR can remain
internal but cannot be promoted to external.

## Swing relationship contract

Each confirmed swing compares with the preceding same-kind swing in the same timeframe and layer.
Equality tolerance is 0.10 ATR14:

- High above tolerance: `HH`; below tolerance: `LH`; inside tolerance: `EH`.
- Low above tolerance: `HL`; below tolerance: `LL`; inside tolerance: `EL`.
- The first same-kind swing is `UNCLASSIFIED`.

## Structure state

- Latest high `HH` plus latest low `HL`: `BULLISH`.
- Latest high `LH` plus latest low `LL`: `BEARISH`.
- Any latest equal relationship (`EH` or `EL`): `RANGE`.
- Other conflicting/one-sided combinations: `TRANSITION`.
- Fewer than two highs and two lows: `INSUFFICIENT_DATA` for that layer.

There is no blended score, confidence percentage, or weighted timeframe result.

## BOS, CHOCH, protected level, and wick breach

- A bullish break requires a confirmed close above the latest eligible confirmed swing high plus
  0.10 ATR14. Bearish is the exact inverse below the swing low.
- A first break is `BOS`. A break in the same direction as the previous confirmed break is `BOS`;
  the first opposite-direction break is `CHOCH`.
- Each swing can trigger at most one confirmed break event; later closes do not duplicate it.
- Bullish break records the latest eligible swing low as protected; bearish break records the latest
  eligible swing high.
- The required buffered close is exposed as the invalidation/acceptance boundary.
- A wick beyond the buffered boundary whose close remains inside is `WICK_BREACH`, not BOS/CHOCH.
  It is evidence for the later Liquidity Engine and has no trade authorization.

## Developing probe

The open candle is compared with the latest confirmed internal and external swing levels. It may say
`PROBING_ABOVE`, `PROBING_BELOW`, `CLOSE_ABOVE_PENDING`, `CLOSE_BELOW_PENDING`, or `NONE`, always with
`decision_eligible=false`. The official structure cannot change until its own timeframe closes.

## Required output per timeframe

- internal and external layer state;
- all retained confirmed swings with stable IDs, origin/confirmation times, ATR, and relation;
- latest and previous high/low;
- latest BOS/CHOCH event and event history;
- protected high/low and exact buffered boundary;
- wick-breach evidence;
- projected external candidate and developing-candle probe;
- explicit data/ambiguity flags.

## Limitations and promotion path

- Confirmed pivots necessarily lag their origin.
- The most recent projected major swing can move or disappear before confirmation.
- BOS/CHOCH terminology varies across traders; JOVADO's definition is the contract above.
- A structural break is not a breakout trade, and a CHOCH is not a reversal guarantee.
- Frozen chart review, boundary tests, walk-forward validation, and live shadow mode are required
  before this engine can influence Trade Readiness or Telegram.

