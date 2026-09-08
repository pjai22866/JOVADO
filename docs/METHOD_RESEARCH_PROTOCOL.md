# JOVADO Method Research and Validation Protocol

**Status:** Active engineering rule  
**Date:** 2026-09-08  
**Scope:** Every new indicator, structure rule, setup, scanner interpretation, risk rule, and live alert condition.

## Purpose

JOVADO will not adopt a trading method merely because it is popular in a blog, video, social post, or inherited codebase. Before implementation, each method receives a short evidence note, an explicit formula/rule contract, frozen examples, tests, and historical/human validation appropriate to its role.

The objective is reproducibility and honest decision support. No technical-analysis method guarantees a profitable trade.

## Source hierarchy

Use sources in this order:

1. Exchange/regulator/provider primary documentation for sessions, instruments, data fields, corporate actions, API limits, market status, and regulatory constraints.
2. The original author/publication or a peer-reviewed paper for an indicator or empirical claim.
3. A mature platform's official documentation only when platform-compatible behaviour is an explicit product requirement.
4. Independent secondary explanations only to clarify terminology; never as the sole authority for a formula or threshold.

Conflicts must be documented. JOVADO does not silently choose whichever definition produces the preferred signal.

## Required method note before code

Each module must document:

```text
method_id and version
trader question answered
authoritative references and access date
exact inputs, units, timeframe and lookback
closed/developing-candle policy
formula or deterministic decision rules
warm-up/minimum-history requirement
threshold source (standard, evidence-based, or JOVADO hypothesis)
missing/stale/corporate-action behaviour
known limitations and prohibited interpretations
frozen examples and expected outputs
validation and promotion criteria
```

Thresholds derived from JOVADO experimentation must be labelled hypotheses and versioned. They must not be described as market standards.

## Non-standard price-action concepts

Support/resistance, swing selection, BOS/CHOCH, order blocks, fair-value gaps, liquidity pools/sweeps, breakout acceptance, and retest quality do not have one universally binding industry formula. For these modules JOVADO will:

1. define observable candle/price/volume inputs;
2. make every window, tolerance, touch, reclaim, close, and invalidation rule explicit;
3. avoid future-bar/look-ahead information in live decisions;
4. expose the source candles/levels used by every conclusion;
5. test synthetic edge cases and frozen real charts;
6. perform out-of-sample/walk-forward checks and human chart review;
7. keep the result at `WAIT`/`INSUFFICIENT_DATA` when required evidence is absent.

“Commonly used” is context, not proof. Strategy rules are promoted only after their behaviour is measurable and accepted for the user's trading style.

## Validation ladder

1. **Contract tests:** types, units, timezones, ordering, completeness, missingness, and immutable IDs.
2. **Formula tests:** hand-calculated or independently calculated examples.
3. **Frozen-chart tests:** named symbols/dates with no future candles available to the engine.
4. **Cross-source checks:** compare provider observations only where definitions and adjustment modes match.
5. **Walk-forward tests:** parameters fixed before the next period; include costs/slippage where outcomes are evaluated.
6. **Human review:** confirm that explanations, plotted evidence, and invalidations match the chart.
7. **Shadow mode:** produce live decisions without Telegram/action promotion until stability and false-positive behaviour are accepted.
8. **Versioned release:** freeze rules/configuration and preserve the historical output under its original version.

## Foundation references checked for snapshot v1

- [Upstox Historical Candle Data V3](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/) defines the supported minute/hour/day/week/month intervals, OHLCV/OI response order, timestamp field, retrieval windows, and historical availability.
- [Upstox Intraday Candle Data V3](https://upstox.com/developer/api-documentation/v3/get-intra-day-candle-data/) defines current-session OHLC candle retrieval and supported intraday intervals.
- [Upstox Market Data Feed V3](https://upstox.com/developer/api-documentation/v3/get-market-data-feed/) defines the WebSocket live stream, initial market-status/snapshot sequence, subsequent real-time updates, and heartbeat behaviour.
- [Upstox Instruments](https://upstox.com/developer/api-documentation/instruments/) recommends `instrument_key` as the unique provider identifier, documents equity ISIN and symbol fields, and describes the daily BOD instrument refresh.
- [NSE Market Timings](https://www.nseindia.com/static/market-data/market-timings) is the authority for the normal equity session and special-session caveat. The exchange calendar/session service—not weekday assumptions—must determine valid closes.
- [NSE Live Equity Market notes](https://www.nseindia.com/market-data/live-equity-market?market=equity) documents that displayed percentage change and 52-week high/low can be adjusted for specified corporate actions, supporting an explicit adjustment-mode field instead of silently mixing raw and adjusted series.

These references justify data semantics only; they do not supply or endorse JOVADO trading signals.

## TradingView-like realtime candle behaviour

The chart may display an evolving candle without allowing that candle to become confirmed evidence:

- [TradingView's execution model](https://www.tradingview.com/pine-script-docs/language/execution-model/) states that an open realtime bar updates as new price or volume data arrives. Its high, low, close, and volume hold the latest available values, and only the closing update becomes committed history.
- [TradingView's higher-timeframe/repainting documentation](https://www.tradingview.com/pine-script-docs/concepts/repainting/) explains that a current higher-timeframe value can fluctuate until that timeframe closes, whereas the prior confirmed value remains fixed.
- [TradingView's alert guidance](https://www.tradingview.com/pine-script-docs/concepts/alerts/) recommends bar-close triggering where a trader needs to avoid a condition that appeared intrabar but disappeared before close.

JOVADO therefore keeps two parallel values per timeframe:

1. **Confirmed Anchor:** immutable closed history used for structural confirmation and reproducible decisions.
2. **Developing Pulse:** the open bar displayed and recalculated from the latest available observations.

For a developing Weekly/Monthly candle, Open is the first exchange session's open, High/Low are the extrema observed so far, Close is the latest available price/close, and Volume is accumulated only when every constituent volume is present. Missing volume stays missing rather than becoming zero. Open interest uses the latest observation and is not summed.

The exchange schedule supplies the actual first/final session and elapsed-time ratio, so holidays and special sessions do not create imaginary bars. A developing higher-timeframe candle is promoted only after its final scheduled exchange close and only when all required constituent Daily candles are confirmed.

### Calendar-month boundary rule

The Monthly bucket belongs to the calendar month, but its tradable start and close are exchange-session boundaries. Price Open comes from the first actual NSE Capital Market session within the month, and final Close comes from the final actual session within it. Therefore, if the first calendar date is closed, the candle opens on the next real session; if the 30th/31st is closed, it confirms after the preceding final session. Non-trading dates never create synthetic zero-volume candles. The API retains the calendar month dates as audit metadata while separately exposing `actual_first_session`, `actual_latest_session`, and the schedule-derived close timestamp.

### NSE Capital Market calendar sources (verified 8 September 2026)

- NSE/CMTR/71775 is the 2026 Capital Market trading-holiday circular.
- NSE/CMTR/72260 adds 15 January 2026 as a Capital Market trading holiday.
- NSE/CMTR/72349 makes Sunday, 1 February 2026 a live Capital Market session from 09:15 through 15:30 IST.
- The annual notice states that Muhurat trading will occur on Sunday, 8 November 2026, but its exact session timings require a subsequent circular. Until that circular is incorporated, JOVADO marks the date pending and refuses to confirm an affected higher-timeframe candle.

Settlement holidays are not copied into the trading-session calendar. For example, 1 April and 26 August 2026 appear in the clearing/settlement calendar but not in the Capital Market trading-holiday circular, so they remain trading sessions in JOVADO.

## Snapshot v1 implementation boundary

The first clean-room foundation implements only:

- canonical instrument identity with provider references;
- explicit source, retrieval time, and adjustment mode;
- strict immutable OHLCV/OI candles;
- separate `CONFIRMED` history and optional `DEVELOPING` candle;
- one shared `as_of` boundary across M/W/D/1H/15m;
- completeness/stale/unavailable states;
- deterministic snapshot fingerprinting.

It performs no provider calls, resampling, indicators, trend, levels, signals, entries, risk calculations, or Telegram delivery. Those are later modules and require their own method notes before implementation.

## Live candle display slice

The first runtime consumer of the canonical finality contract is the chart-only
`POST /api/v1/chart-intelligence/live-candle` boundary:

- it returns at most one explicitly labelled `DEVELOPING` candle for the selected M/W/D/1H/15m timeframe;
- 15m, 1H, and Daily previews come from the Upstox V3 intraday candle endpoint;
- Weekly and Monthly previews aggregate the current calendar period's observed Daily provider rows;
- Monthly display identity always remains the first through last calendar date;
- the response carries `visual_preview_only` and `excluded_from_confirmed_decisions` quality flags;
- no developing value enters the inherited decision report, level engine, entry gate, or confirmed snapshot;
- the frontend updates the last chart bar in place, polls every 15 seconds only during the regular market window, and falls back to a 60-second check outside it;
- the existing confirmed-analysis refresh runs just after each 15-minute boundary, so a closed provider bar replaces its preview.

The Weekly/Monthly preview reports that final promotion still requires the
versioned exchange-calendar service. A regular-session boundary estimate is
permitted for display suppression only; it must never confirm a candle or
trigger a trade decision.
