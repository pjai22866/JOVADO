# JOVADO Market Regime Engine v1

Status: implemented as a clean-room calculation foundation on 2026-09-10.

Version: `jovado-market-regime-1.0.0`.

## Purpose and boundary

The Market Regime Engine describes the condition of an explicitly supplied market index before a
stock setup is evaluated. For India, the orchestrator can normally supply NIFTY 50, but the engine
does not hard-code or guess the benchmark.

It combines already-versioned JOVADO trend, market-structure and velocity evidence with separate
realized-volatility, optional NSE breadth and optional India VIX context. It does not average these
dimensions into a numeric score, issue BUY/SELL, choose a stock or authorize a trade.

The module accepts immutable canonical M/W/D/1H/15m input, performs no provider/database I/O and
imports no inherited Quantora analyzer.

## Method references

- Fidelity's DMI/ADX guide says ADX attempts to measure trend strength independent of direction;
  readings above 25 typically indicate a strong trend and readings below 20 a trendless market:
  <https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/DMI>
- Fidelity defines ATR as gap-aware average true range and notes that expanding ATR means increasing
  volatility while low ATR accompanies quiet or sideways periods:
  <https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/atr>
- Fidelity defines ATRP as ATR divided by close, expressed as a percentage, which makes volatility
  comparable across different price levels:
  <https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/atrp>
- NSE exposes advances, declines and unchanged counts in its official equity market data and
  historical reports:
  <https://www.nseindia.com/market-data/live-equity-market>
- Fidelity documents the advance/decline line as cumulative advances minus declines and describes
  index-versus-breadth divergence as possible weakening/reversal evidence:
  <https://www.fidelity.com/learning-center/trading-investing/advance-decline>
- NSE defines India VIX as expected NIFTY volatility over the next 30 calendar days, derived from
  NIFTY option bid/ask prices:
  <https://www.nseindia.com/static/products-services/indices-indiavix-index>

These references define the standard indicators and raw-data meaning. JOVADO's ratios, thresholds,
state names, top-down combination rules and finality policy are transparent versioned product rules.

## Input contract

`MarketRegimeRequest` contains:

- required canonical market-index snapshot;
- optional confirmed/developing `BreadthSeries` for an explicitly named universe;
- optional canonical India VIX snapshot.

Breadth observations state their timeframe, period end, observation time, finality, universe count,
advances, declines and unchanged. The three counts must exactly equal the declared universe. Optional
fields support 52-week highs/lows and percentages above 20/50/200-day averages without fabricating
them when a provider does not supply them.

## Per-timeframe regime

Each of Monthly, Weekly, Daily, 1H and 15m is evaluated independently using confirmed evidence.

The engine reuses:

- JOVADO Trend Analyzer state, phase, health, ADX and +DI/-DI;
- Internal and External Market Structure state;
- Velocity pace, acceleration/deceleration and path quality.

Classification rules:

- bullish trend with ADX at least 25: `TRENDING_UP`;
- bearish trend with ADX at least 25: `TRENDING_DOWN`;
- sideways state or ADX below 20: `RANGE`;
- ADX between 20 and 25 or unclear direction: `TRANSITION`.

If trend direction and confirmed External Structure directly disagree, the output is downgraded to
`TRANSITION` with `MIXED` directional bias. This prevents a single indicator from overruling
confirmed structure.

## Realized volatility

The engine calculates Wilder ATR(14) as a percentage of each confirmed close:

```text
ATR% = ATR(14) / close * 100
relative_ATR% = current ATR% / median(previous 20 ATR% values)
```

The current bar is excluded from its own baseline. At least five prior warmed ATR% values are
required; shorter baselines remain visible through `baseline_bars`.

- below 0.75x: `QUIET`;
- 0.75x to below 1.25x: `NORMAL`;
- 1.25x to below 1.75x: `EXPANDING`;
- 1.75x or higher: `HIGH`.

Direction compares current ATR% with its value five confirmed bars earlier using a 10% boundary:
`CONTRACTING`, `STABLE` or `EXPANDING`. ATR remains non-directional.

## Breadth context

Only an observation whose confirmed period end exactly matches the market candle is used. Missing
breadth is not forward-filled.

```text
A/D ratio = advances / declines
net share = (advances - declines) / (advances + declines)
```

- net share above +0.10: `BROADLY_POSITIVE`;
- below -0.10: `BROADLY_NEGATIVE`;
- otherwise: `BALANCED`.

The five-observation change in net share supplies `IMPROVING`, `STABLE` or `DETERIORATING` breadth.
Rising market trend with broadly negative breadth is `NEGATIVE_DIVERGENCE`; the bearish mirror is
`POSITIVE_DIVERGENCE`. This is warning/confirmation evidence, not a reversal forecast.

## India VIX context

India VIX remains separate from realized ATR. It is aligned by exact confirmed market period and
compared with the median of its previous 20 confirmed values:

- below 0.75x: `DEPRESSED`;
- 0.75x to below 1.25x: `NORMAL`;
- 1.25x to below 1.75x: `ELEVATED`;
- 1.75x or higher: `EXTREME`.

The engine does not claim that an absolute VIX number has the same meaning in every market era.

## Top-down context

Confirmed Monthly, Weekly and Daily regimes produce one descriptive alignment:

- bullish or bearish aligned;
- bullish/bearish with range;
- range-dominant;
- mixed;
- insufficient data.

The environment is `SUPPORTIVE`, `DEFENSIVE`, `NEUTRAL`, `MIXED` or `INSUFFICIENT_DATA`. Contrary
breadth and extreme volatility can downgrade a supportive context to mixed, but they never create a
trade call. Intraday 1H/15m states remain visible separately and cannot rewrite confirmed higher-
timeframe history.

## Live/developing boundary

A developing market candle and developing breadth observation can create separately labelled
pressure previews. Both always set `decision_eligible=false`. They cannot change confirmed regime,
top-down alignment, breadth divergence or volatility state.

## API

`POST /api/v1/research-v2/market-regime`

The response carries the market snapshot and reused trend/structure/velocity report IDs, all five
timeframe states, exact optional-context status, top-down context and `trade_authorization=false`.

## Verification

Fixtures cover strong up/down trends, range classification, negative and positive breadth
divergence, breadth universe validation, strict no-forward-fill alignment, ATR% expansion, separate
India VIX extremes, developing-candle isolation, missing optional inputs, report-lineage validation,
deterministic API output, absence of scores/confidence and the clean-room import boundary.
