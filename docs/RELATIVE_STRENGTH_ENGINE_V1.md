# JOVADO Relative Strength Engine v1

Status: implemented as a clean-room calculation foundation on 2026-09-10.

Version: `jovado-relative-strength-1.0.0`.

## Purpose and boundary

This engine answers a narrow question: is a stock gaining or losing ground relative to an explicitly
selected broad-market benchmark and, when supplied, its sector benchmark? This is Relative Strength
Comparison, not RSI. It does not combine the two benchmarks into a score, rank, confidence
percentage, BUY/SELL label or trade authorization.

The module is calculation-only. It accepts immutable canonical M/W/D/1H/15m snapshots for the stock
and benchmarks, performs no provider/database I/O, and imports no inherited Quantora analyzer.

## Standard-method references

- Fidelity defines Relative Strength Comparison as the security price divided by the base security
  or index price. A rising line means outperformance; a falling line means underperformance:
  <https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/relative-strength-comparison>
- TradingView's Compare tool describes comparing a security with benchmark assets and within its
  sector, and percentage normalization when prices have different scales:
  <https://www.tradingview.com/support/solutions/43000543053-how-to-use-the-compare-tool/>
- TradingView defines performance over an interval as percentage change from an anchor value:
  <https://www.tradingview.com/support/solutions/43000736064-performance/>
- Fidelity's chart-indicator reference records the same price/base-security ratio formula:
  <https://www.fidelity.com/products/atp/pdf/ATPChartingIndicators.pdf>

The sources define the standard ratio and performance comparison. JOVADO's thresholds, windows,
limited-history states and confirmed-pivot rules are explicit versioned product rules.

## Input contract

`RelativeStrengthRequest` contains the target stock's canonical snapshot, exactly one `MARKET`
benchmark snapshot, and an optional `SECTOR` benchmark snapshot.

Benchmark identity is explicit. The engine never guesses a sector index and does not hard-code
NIFTY 50 for every security. A later orchestration layer must map each stock to the appropriate
market and NSE sector benchmarks.

Stock and benchmark data must use the same market timezone. Each timeframe must also use the same
adjustment mode. Raw and split-adjusted series, for example, are rejected instead of silently mixed.
An unknown-but-equal adjustment mode remains visible as a quality flag.

## Exact alignment and finality

Only stock and benchmark candles with the exact same confirmed `end_at` timestamp are compared.
Missing benchmark observations are not forward-filled. Unmatched observations are counted in
quality flags.

Open candles are kept separate. A developing stock-to-benchmark ratio can be returned only when
both developing candles have the same period end. It is always `decision_eligible=false` and cannot
change the confirmed direction, pivot, breakout or divergence.

## Core calculations

For every aligned confirmed candle:

```text
raw_ratio = stock_close / benchmark_close
normalized_index = raw_ratio / first_aligned_ratio * 100
```

The raw ratio preserves the standard calculation; normalization makes differently priced series
easy to chart from the same 100 anchor.

The engine reports separate 5, 20 and 60-bar windows:

```text
stock_return = current_stock / anchor_stock - 1
benchmark_return = current_benchmark / anchor_benchmark - 1
relative_return = current_ratio / anchor_ratio - 1
```

A falling stock can still outperform if it falls less than its benchmark. A rising stock can
underperform when its benchmark rises faster.

At least six aligned candles are required. A series with 6–60 aligned candles is `PROVISIONAL`; 61
or more is `FULL`. Unavailable 20/60-bar windows remain explicitly insufficient, so a newly listed
IPO receives limited honest evidence rather than invented Monthly history.

## Transparent states, not scoring

Direction uses the 20-bar relative return when available, otherwise the 5-bar return:

- above +1%: `OUTPERFORMING`;
- below -1%: `UNDERPERFORMING`;
- otherwise: `MATCHING`.

Relative momentum compares the latest five-bar ratio return with the immediately preceding
five-bar ratio return. A difference above +0.5 percentage points is `IMPROVING`, below -0.5 is
`FADING`, otherwise `STABLE`. If those equal windows do not exist, momentum and its combined state
remain explicitly unavailable.

The resulting descriptive states are leading and improving, leading but fading, lagging but
improving, lagging and weakening, matching the benchmark, or out/underperformance with momentum
unavailable.

Market and sector states are never averaged. A stock can correctly lead the market while lagging
its own sector.

## Pullback, pivot and divergence evidence

For JOVADO's pullback workflow, the latest five-bar stock return and relative return are read
together:

- stock flat/down while relative return is non-negative: `HOLDING_RELATIVE_STRENGTH`;
- stock flat/down while relative return is negative: `LOSING_RELATIVE_STRENGTH`;
- otherwise: `NOT_IN_PULLBACK`.

Confirmed ratio pivots use two left and two right bars. A ratio close beyond a previously confirmed
pivot plus the versioned 0.1% boundary records an auditable up/down Relative Strength break. The
event references its pivot ID and remains evidence, not trade permission.

Price-versus-ratio divergence reuses exact JOVADO Market Structure swing IDs:

- bullish: confirmed lower price swing low with a higher stock/benchmark ratio;
- bearish: confirmed higher price swing high with a lower ratio.

Internal and External structure evidence remain separately labelled.

## API

`POST /api/v1/research-v2/relative-strength`

The response includes the target snapshot and structure report IDs, separate market and optional
sector comparisons, all five canonical timeframes, data coverage and quality flags. Every response
sets `trade_authorization=false`.

## Verification

Fixtures cover exact ratio/normalization arithmetic, rising and falling outperformance,
underperformance despite a positive stock return, separate market/sector states, missing-sector
degradation, new-IPO provisional analysis, strict timestamp alignment, adjustment-mode rejection,
developing-preview isolation, pullback strength, equal-window momentum, confirmed ratio breakout,
structure-linked divergence, deterministic API output, absence of score/confidence and the
clean-room import boundary.
