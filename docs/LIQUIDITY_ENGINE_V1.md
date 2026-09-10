# JOVADO Liquidity Sweep/Reclaim Engine v1

**Method ID:** `jovado-liquidity-1.0.0`  
**Status:** Clean-room evidence contract  
**Decision boundary:** Descriptive only; a sweep or reclaim never authorizes a trade.

## Purpose

Identify when confirmed price structure is penetrated, whether price reclaims that structure, and
what happens afterward. The engine preserves the exact pool origin, sweep candle, reclaim candle,
invalidation date, follow-through and higher-timeframe level context for M/W/D/1H/15m separately.

## References checked

- Fidelity defines a false breakout as price breaking out and returning through the breakout price:
  <https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/learning-center/Idenitfying-Chart-Patterns.pdf>
- StockCharts documents false breakouts and closes back through resistance:
  <https://chartschool.stockcharts.com/table-of-contents/chart-analysis/support-and-resistance>
- TradingView community implementations commonly separate a confirmed swing penetration from a
  reclaim close. These are implementation references, not market standards:
  <https://www.tradingview.com/script/60Pk7UmJ-Institutional-Liquidity-Sweep-PickMyTrade/> and
  <https://www.tradingview.com/script/zdkcpFrg-Sweep-Reclaim-Entry-Engine-trade-w-samet/>
- CME cautions that visible depth alone does not establish market liquidity. JOVADO therefore uses
  “liquidity pool/sweep” as a price-action label and does not claim to observe hidden orders:
  <https://www.cmegroup.com/education/articles-and-reports/assessing-liquidity>

There is no binding universal definition of an ICT-style sweep. Every threshold below is a
versioned JOVADO hypothesis requiring chart review and walk-forward validation.

## Confirmed pools

Each timeframe independently creates pools from:

1. confirmed External swing highs/lows;
2. confirmed Internal swings not already represented by an External swing;
3. equal-high/equal-low clusters whose complete price span is within `0.10 ATR14`; and
4. latest completed Monthly/Weekly/Daily high/low references supplied by the Levels Engine.

High pools are `BUY_SIDE`; low pools are `SELL_SIDE`. A pool is usable only after its final source
has confirmed. The engine never uses projected swings.

## Penetration and reclaim

- A penetration must exceed the pool boundary by at least `0.05 ATR`.
- Below a sell-side pool implies a potential bullish sweep; above a buy-side pool implies bearish.
- Reclaim requires a confirmed close through the entire pool plus `0.02 ATR`.
- Reclaim may occur on the sweep candle or within the next three confirmed candles.
- Penetration is shallow below `0.35 ATR`, controlled through `0.75 ATR`, and deep above it. This is
  descriptive evidence, not a quality score.
- Without reclaim, a confirmed close at least `0.15 ATR` through the pool becomes
  `ACCEPTED_BREAK`, not a sweep reversal.

## After reclaim

- Follow-through is at least `0.75 ATR` in the reclaim direction within five confirmed candles.
- Bullish reclaim invalidates on a later close below the sweep low minus `0.05 ATR`.
- Bearish reclaim invalidates above the sweep high plus `0.05 ATR`.
- Lifecycle is `FRESH`, `ARMED`, `SWEPT_PENDING_RECLAIM`, `RECLAIMED`, `FOLLOW_THROUGH`,
  `FAILED_RECLAIM`, `ACCEPTED_BREAK`, or `EXPIRED_NO_RECLAIM`. Pending is used only while the
  three-bar reclaim window is genuinely open.
- One confirmed pool produces at most one historical sweep lifecycle. It is not repeatedly counted
  after that reference has been penetrated.

## Evidence retained

Every event contains exact sweep/reclaim candle IDs, dates, indexes, penetration ATR, reclaim delay,
candle close location, body size, rejection wick, relative volume, follow-through, invalidation and
matching Support/Resistance zone IDs/timeframes.

Ordinary candle volume cannot prove whether institutions bought or sold, so volume remains context
only. A sweep at Monthly/Weekly/Daily support may become useful to the later Pullback Setup Engine,
but this module does not produce BUY/SELL, entry, stop or target.

## Live candle policy

The developing candle may show `APPROACHING`, `PENETRATING`, or `RECLAIM_CLOSE_PENDING`. Every live
probe has `decision_eligible=false`; confirmed pool state cannot change until its own timeframe closes.

## API

`POST /api/v1/research-v2/liquidity` accepts an immutable canonical snapshot and internally composes
the matching Market Structure and Support/Resistance evidence. It performs no provider fetch,
database write, notification or order action.

## Promotion gates

Frozen examples, manual chart labels, boundary tests, walk-forward outcomes and live shadow mode are
required before Liquidity evidence can influence Trade Readiness or Telegram alerts.
