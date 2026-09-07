# JOVADO Chart Intelligence blueprint

Status: final implementation contract. The initial provider-neutral contract and deterministic trend/structure foundation are now implemented in JOVADO; later analysis, parity, persistence, job, and trade-map layers remain governed by this blueprint. Quantora remains untouched.

This is the primary blueprint for JOVADO's **Chart Intelligence** and future **AI Trade Agent**. It consolidates the legacy Smart Analysis, entry-check and SMC/order-block behavior into clear boundaries without assuming Quantora's database or API shape.

## 1. Outcome and safety boundary

JOVADO will turn closed market candles and optional market context into an auditable report containing:

- Monthly, Weekly, Daily, 1H and 15m trend and structure.
- Momentum and ADX, RSI, EMA and volume confirmations.
- Support/resistance zones and multi-timeframe confluence.
- Consolidation and no-trade gates.
- Breakout/breakdown status, invalidation and targets.
- Context-qualified candlestick patterns.
- Multi-timeframe order blocks with freshness, retest and invalidation state.
- One clear trade-map action with its conditions and risk boundaries.
- A complete deterministic explanation of how the result was produced.

This is **decision support only**. It does not place orders, manage a broker account, guarantee a result or promise profitability. Every output is conditional on the supplied data and declared rules. The user remains responsible for any trading decision.

India/NSE is the first market. US and crypto support may be added later through new market-data and calendar adapters; India-specific behavior must not be weakened to anticipate them.

## 2. Keep the layers separate

The following layers have different responsibilities and must not be mixed in routes, React components or provider adapters.

| Layer | Owns | Must not own |
|---|---|---|
| 1. Market-data integration | Fetching, database reads, symbol resolution, timestamps, provider provenance and freshness | Indicators, signals or trade actions |
| 2. Normalization | Canonical candles, validation, resampling and input fingerprint | Provider fallback policy or trading rules |
| 3. Deterministic features | Trend, structure, indicators, zones, consolidation, breakouts, patterns and order blocks | UI wording or model-generated prose |
| 4. Decision policy | Gates, confirmations, legacy score compatibility, trade-map action and risk eligibility | Data fetching or chart rendering |
| 5. Immutable report | Typed result, evidence, lineage, warnings and unavailable dependencies | Hidden recalculation |
| 6. API and UI | Authorization, job status, retrieval and faithful presentation | Recomputing levels, targets or scores |
| 7. AI narrative — deferred | Plain-language explanation of a frozen report | Changing or inventing any deterministic value |

Two legacy calculation families must remain distinguishable during migration:

- **Smart Analysis**: `SmartSignalEngine`, `TradeSetupGenerator`, multi-timeframe entry checks and action levels.
- **SMC**: structure, liquidity, BOS/CHOCH, FVG, order blocks, confluence scoring and risk helpers.

Both are deterministic. The first implementation wraps each behind a versioned adapter and proves parity. A later unified rule set may consume their normalized features, but only as an explicitly new version with approved golden-output differences.

## 3. Module contracts

Names may be adapted to Quantora's conventions after the audit; responsibilities may not.

| Module | Input | Output |
|---|---|---|
| `instrument_resolver` | User symbol/instrument ID and instrument master | Canonical instrument identity, market, exchange, type, sector and benchmark |
| `market_data_gateway` | Instrument, timeframe, range and provider policy | Provider observations with source and retrieval time |
| `candle_normalizer` | Provider observations | Valid canonical candle series plus quality findings |
| `timeframe_builder` | Valid lower-timeframe series and exchange calendar | Closed M/W/D/1H/15m series without lookahead |
| `indicator_engine` | One candle series and versioned settings | EMA, RSI, ADX/DI, ATR, MACD, volume and other primitive values |
| `structure_engine` | One candle series | Swings, HH/HL/LH/LL, bias, BOS, CHOCH, sweeps and freshness |
| `zone_engine` | Candles, structure and indicators | Support/resistance, Fibonacci, FVG, volume-profile and confluence zones |
| `order_block_engine` | Candles and confirmed BOS events | Bullish/bearish order blocks and lifecycle state per timeframe |
| `setup_state_engine` | Structure, zones and candles | Consolidation and breakout/breakdown lifecycle |
| `context_engine` | Instrument features plus optional benchmark, sector, delivery and F&O data | Regime, relative strength, participation and derivatives context |
| `rule_engine` | Complete feature bundle and pinned manifest | Ordered pass/fail/unknown evidence and score components |
| `trade_map_engine` | Gated evidence, levels and risk settings | One primary action, watch conditions, invalidation and targets |
| `report_assembler` | Inputs, features, rules and trade map | Immutable `ChartIntelligenceReport` |
| `bulk_runner` | Frozen universe/as-of/config | Per-symbol reports and stable ranked summary |
| `narrative_adapter` | One stored report | Optional separate explanation artifact; deferred |

Domain modules accept typed objects/dataframes. They must not import Streamlit, React, FastAPI request objects, ORM rows or provider SDK response types. The API and UI never contain calculation rules.

## 4. Canonical input contract

### Analysis envelope

```json
{
  "schema_version": "chart-intelligence.input.v1",
  "request_id": "uuid",
  "as_of": "2026-09-04T10:30:00Z",
  "instrument": {
    "instrument_id": "stable-internal-id",
    "market": "IN",
    "exchange": "NSE",
    "symbol": "RELIANCE",
    "instrument_type": "EQUITY",
    "currency": "INR",
    "timezone": "Asia/Kolkata",
    "sector_id": null
  },
  "series": {
    "1M": null,
    "1W": null,
    "1D": null,
    "1H": null,
    "15m": null
  },
  "benchmark_series": null,
  "sector_series": null,
  "derivatives_snapshot": null,
  "seasonality_snapshot": null,
  "configuration": {
    "engine_version": "legacy-composite-v1",
    "rule_set_version": "legacy-composite-v1",
    "config_version": "version-id",
    "include_incomplete_bar": false
  }
}
```

### Canonical candle

```json
{
  "ts": "2026-09-04T04:45:00Z",
  "trading_date": "2026-09-04",
  "open": "1388.10",
  "high": "1401.00",
  "low": "1382.25",
  "close": "1397.40",
  "volume": 1234567,
  "delivery_pct": "47.20",
  "open_interest": null,
  "source": "provider-id",
  "is_complete": true,
  "received_at": "2026-09-04T10:16:00Z",
  "quality_flags": []
}
```

Intraday candles require `ts`. Daily, weekly and monthly candles require `trading_date`. A provider may supply both only when the adapter documents their relationship. Decimal market values remain exact at storage/API boundaries.

### Timeframe roles

| Timeframe | Role | May authorize |
|---|---|---|
| Monthly (`1M`) | Macro regime and major historical zones | Context only; never a precise entry |
| Weekly (`1W`) | Primary directional bias and major structure | Permit or block direction |
| Daily (`1D`) | Main setup, consolidation, swing structure and major action levels | Setup-ready state |
| 1H | Tactical alignment, nearer zones and breakout quality | Strengthen/weaken a Daily setup |
| 15m | Closed-candle trigger confirmation and local invalidation | Confirm an otherwise valid action |

Monthly and Weekly may be derived from Daily when the exchange calendar and adjustment mode are known. 1H and 15m require verified intraday data. A missing timeframe is `UNKNOWN`, never silently neutral or bullish/bearish.

### Input invariants

- Use closed candles only by default; no repainting or future data.
- Order bars oldest to newest and enforce uniqueness by instrument/timeframe/time.
- Require positive prices; `high >= max(open, close, low)` and `low <= min(open, close, high)`.
- Volume and open interest are non-negative when present.
- Missing is not zero. Missing delivery data stays `null`; do not copy the legacy yfinance `0.0` placeholder.
- Declare source, exchange timezone, timeframe and corporate-action adjustment mode.
- Reject mixed raw/adjusted series and incompatible benchmark dates.
- Each analyzer owns its minimum lookback and returns `INSUFFICIENT_DATA` when unmet.
- Resampling uses the exchange calendar and records partial weeks/months.
- Fingerprint all normalized inputs used for the report.

## 5. Deterministic analysis contract

### 5.1 Data gate

Before analysis, classify each required dependency as `AVAILABLE`, `STALE`, `MISSING`, `NOT_APPLICABLE` or `FAILED`. The overall report is `COMPLETE`, `PARTIAL`, `INSUFFICIENT_DATA` or `FAILED`.

No trade action may be produced when the primary Daily series is stale, malformed, mixed-adjustment or too short. Optional missing context produces a visible partial report and `UNKNOWN` evidence rather than an invented neutral score.

### 5.2 Trend and structure

For every available M/W/D/1H/15m timeframe, return:

- Bias: `BULLISH`, `BEARISH`, `NEUTRAL` or `UNKNOWN`.
- EMA state, using versioned periods and exact legacy warm-up behavior.
- Latest confirmed swing high/low and HH/HL/LH/LL state.
- Latest BOS/CHOCH direction, level, candle and age.
- Structure freshness and invalidation level.
- Phase: trending, pullback, range/consolidation or transition.

Then return an alignment state: `FULLY_BULLISH`, `MOSTLY_BULLISH`, `MIXED`, `MOSTLY_BEARISH`, `FULLY_BEARISH` or `UNKNOWN`. Higher timeframes define permission; lower timeframes refine timing. A 15m signal cannot override a conflicting Weekly hard gate.

### 5.3 Momentum and participation confirmations

Compute momentum separately from structure:

- RSI value, zone, slope and divergence when enough history exists.
- ADX strength and +DI/-DI direction.
- EMA 20/50/200 alignment and price relationship; preserve other legacy EMAs where required for parity.
- MACD/momentum state used by the legacy analyzer.
- Volume versus its configured baseline, volume trend and OBV evidence.
- NSE delivery behavior and institutional evidence when actually available.

These are confirmations, warnings or score inputs. RSI, a candle pattern or volume alone must never create a buy/sell action.

### 5.4 Support/resistance and confluence

Build zones—not misleading single-price certainties—from:

- Confirmed swing highs/lows and BOS/CHOCH levels.
- Daily 20-session and Weekly 12-week action levels.
- Fibonacci 50%/61.8% and other pinned legacy retracements.
- EMA 20/50/200, anchored VWAP and volume-profile POC/HVN.
- Fair value gaps and valid order blocks.
- Consolidation range high/low and confirmed breakout/retest levels.

Cluster levels within a versioned percentage or ATR tolerance. Each zone records:

- `SUPPORT`, `RESISTANCE` or `FLIP` role.
- Low/high/representative price.
- Source level IDs and their timeframes.
- Number of distinct timeframes and source types.
- Distance from current price, freshness and touch count.
- Invalidation boundary and whether price is inside, near, above or below.

Confluence strength must reward independent timeframes/source types, not repeated indicators derived from the same level. Monthly/Weekly zones rank above 15m zones for importance; the nearest valid zone is not automatically the strongest.

### 5.5 Consolidation and no-trade gate

Detect consolidation independently on Daily, 1H and 15m using a versioned minimum-bar count and ATR/range-width rule. Return range high, range low, width, bar count, compression and volume behavior.

Canonical state:

- `NO_RANGE`: no stable consolidation.
- `FORMING`: compression exists but minimum duration/quality is not met.
- `RANGE_CONFIRMED`: valid range; new breakout trade must wait.
- `BREAKOUT_PENDING_CONFIRMATION` or `BREAKDOWN_PENDING_CONFIRMATION`.
- `RELEASED`: confirmed move has cleared the gate.
- `FAILED`: attempted break returned through the range or violated its invalidation rule.

While `FORMING` or `RANGE_CONFIRMED`, the default action is `WAIT`/`NO_TRADE`, not an early breakout entry. A support-bounce play inside a range is allowed only under its own explicitly enabled, separately reported rule set.

Hard `NO_TRADE` conditions include invalid/stale primary data, unresolved adjustment mismatch, inadequate liquidity/volume under the pinned policy, impossible risk geometry, or a required higher-timeframe conflict. Soft conflicts produce `WAIT` or `AVOID`, not a fabricated high-confidence call.

### 5.6 Breakout and breakdown lifecycle

Track each direction separately with a closed-candle state:

- `NONE`
- `APPROACHING_LEVEL`
- `RANGE_READY`
- `CLOSE_CONFIRMED`
- `PENDING_15M_CONFIRMATION`
- `CONFIRMED`
- `RETEST_HOLDING`
- `FAILED_BACK_INSIDE`
- `INVALIDATED`

A breakout requires a close above the range/resistance plus the configured buffer. A breakdown mirrors this below support. Wick-only breaches are evidence but not confirmation. Volume expansion, ADX/DI direction, structure BOS and 15m alignment confirm quality according to the pinned rule manifest.

For every valid move return:

- Trigger level and confirmation candle.
- Failure/invalidation boundary.
- Measured-move target from range height.
- Next valid S/R target.
- ATR/R-multiple targets required by the active legacy setup.
- Selected target policy and limiting reason.

Targets are scenarios, not predictions. If no defensible target is available, return `null` and explain why.

### 5.7 Candlestick patterns only in context

Patterns such as rejection/pin bars, engulfing candles, inside bars and shrinking bodies may be detected from closed candles. A pattern is actionable evidence only when it occurs:

- At or inside a valid S/R, FVG or order-block zone.
- During a defined pullback/retest or after a confirmed range break.
- In a direction permitted by higher-timeframe structure.

The report records pattern, timeframe, candle time, nearby zone IDs and whether context validation passed. A pattern without context is informational and contributes no action by itself.

### 5.8 Multi-timeframe order blocks

Preserve the legacy SMC definition: a bullish order block is the last bearish candle before a confirmed bullish BOS; a bearish order block is the last bullish candle before a confirmed bearish BOS. Body-versus-wick zone construction is configuration, pinned by version.

Detect and report order blocks independently on M/W/D/1H/15m. Each block includes:

- Stable ID, timeframe, direction, origin candle and origin BOS evidence ID.
- Zone low/high and body/wick mode.
- State: `FRESH`, `RETESTED` or `INVALIDATED`.
- Creation age, first-retest candle, touch count and current distance.
- Invalidation: bullish close below the zone low; bearish close above the zone high, unless a versioned compatibility rule explicitly differs.
- Confluence IDs for overlapping S/R, Fibonacci, FVG, volume-profile or other-timeframe order-block zones.

`FRESH` means no later candle has re-entered the zone. `RETESTED` means price entered and the block remains valid. `INVALIDATED` means it is excluded from new actions but retained in the report for audit. The legacy `mitigated` state maps to invalid-for-new-entry unless its exact source behavior is retained under a compatibility version.

An order block strengthens a setup; it never overrides no-trade, higher-timeframe or risk gates.

## 6. Trade-map contract

The report has one primary action and optional watch conditions. Evaluate actions in this priority order so risk/exit information cannot be hidden by a new-entry signal.

| Action | Required meaning |
|---|---|
| `EXIT_OR_SELL_BELOW_INVALIDATION` | A held/considered long has closed below its declared support, order-block or setup invalidation. “Sell” means dispose of/exit the long; it does not create an automatic short order. Show the boundary and failed evidence. |
| `SELL_OR_AVOID_BELOW_BREAKDOWN` | Support/range breakdown is confirmed. For parity this means exit/avoid long exposure; it does not create an automatic short order. |
| `NO_TRADE` | A hard data, higher-timeframe, liquidity, consolidation or risk gate blocks a new position. |
| `BUY_NEAR_SUPPORT` | Price is in/near a valid multi-timeframe support zone, the zone has held, higher-timeframe direction permits long, a contextual bullish confirmation exists and risk/reward passes. |
| `BUY_ABOVE_BREAKOUT` | A closed candle cleared resistance/range plus buffer, required volume/ADX/structure confirmation passed, and 15m is confirmed or the pinned policy explicitly allows pending confirmation. |
| `WAIT` | A valid setup is forming but price, closed-candle, 15m, retest or confirmation condition is unfinished. State the exact next condition. |
| `AVOID` | The instrument is analyzable but structure, participation or reward/risk is unfavorable or conflicted. State what would change the view. |

Every action contains:

- `action`, `direction`, `status` and deterministic reason.
- Entry zone or trigger; never a false single-price precision when a zone is intended.
- Stop/invalidation level and evidence source.
- T1/T2/T3 with basis, R multiple and legacy booking percentages where applicable.
- Risk per unit, reward/risk to each target and minimum acceptable reward/risk.
- Conditions passed, failed, unknown and still awaited.
- Expiry/staleness rule and next evaluation event.

### Risk boundaries

- No action without a price-based invalidation.
- Position size, if shown, is informational: `risk budget / absolute(entry - stop)` and must respect configured account/position caps.
- Reject or downgrade setups whose stop is zero/negative, on the wrong side of entry, too tight for tick/ATR noise or wider than the allowed risk percentage.
- Do not move a stop or target after report creation; create a new report/version on the next closed candle.
- Apply slippage, fees, liquidity and gap-risk warnings where the required data exists.
- A target behind entry, an inverted zone or non-finite value is a hard failure.
- Preserve the legacy T1/T2/T3 booking contract—40%/35%/25% at 1R/2.5R/4R—only for the setup versions that use it.

## 7. Canonical report

```json
{
  "schema_version": "chart-intelligence.report.v1",
  "run_id": "uuid",
  "as_of": "2026-09-04T10:30:00Z",
  "instrument": {},
  "engine_version": "legacy-composite-v1",
  "rule_set_version": "legacy-composite-v1",
  "config_version": "version-id",
  "input_fingerprint": "sha256:...",
  "status": "COMPLETE",
  "freshness": {},
  "timeframes": {
    "1M": {}, "1W": {}, "1D": {}, "1H": {}, "15m": {}
  },
  "alignment": {},
  "momentum": {},
  "zones": [],
  "confluence_zones": [],
  "consolidation": {},
  "breakout_breakdown": {},
  "candlestick_patterns": [],
  "order_blocks": [],
  "context": {},
  "score": {},
  "trade_map": {},
  "evidence": [],
  "data_quality": [],
  "unavailable_dependencies": [],
  "errors": [],
  "lineage": {}
}
```

Required semantics:

- Values are typed numbers/enums; display-formatted text is a UI concern.
- Every score contribution and action condition references stable evidence IDs.
- Evidence records rule ID/version, timeframe, source feature, observed value, threshold, `PASS`/`FAIL`/`UNKNOWN`, points and deterministic explanation.
- Lineage records providers, series ranges, latest closed candle, resampling, adjustment mode, adapter versions and configuration hashes without secrets.
- Partial data remains visible. `UNKNOWN` is never coerced to `FAIL`, zero or neutral unless an explicitly pinned legacy compatibility rule requires it.
- Reports are immutable. Bulk and single-symbol runs using the same input fingerprint/config must agree.

## 8. Legacy compatibility manifest

Functional parity comes before rule redesign.

The Smart Analysis adapter must retain the observed score order: market regime; structure/freshness and BOS; Fibonacci; pullback; FVG; liquidity sweep; level-score floor; delivery; volume; sector relative strength; F&O; ATR; Weekly/Monthly alignment; EMA; RSI divergence; volume profile; institutional behavior; trend efficiency; anchored VWAP; Bollinger compression; sector rotation; breakout/retest; volatility regime; RSI plus ADX/DI; Nifty relative strength; OBV divergence; indicator cap; seasonality; final Nifty-laggard cap.

```text
total = structure_score
      + level_score
      + delivery_score
      + indicator_score
      + regime_penalty
      + seasonality_score
```

Preserve the level-score floor at `-12`, indicator-score cap at `[-12, 12]`, final Nifty `LAGGARD` cap at `5`, and reported maximum score `90` under `smart-legacy-v1`.

Confidence and signal are independent mappings.

| Total | Confidence | Band |
|---:|---:|---|
| `>= 30` | `min(95, 70 + total)` | `VERY_HIGH` |
| `>= 18` | `min(80, 55 + total)` | `HIGH` |
| `>= 8` | `min(65, 40 + total)` | `MODERATE` |
| `>= 0` | `max(20, 30 + total)` | `LOW` |
| `< 0` | `max(5, 25 + total)` | `VERY_LOW` |

| Total | Signal | Signal type |
|---:|---|---|
| `>= 25` | `STRONG_BUY` | Fibonacci-confirmed `TRIGGER`; otherwise `SETUP_READY` |
| `>= 12` | `BUY` | Fibonacci-confirmed `TRIGGER`; otherwise `SETUP_READY` |
| `>= -5` | `HOLD` | `NO_SETUP` |
| `>= -18` | `SELL` | `SETUP_READY` |
| `< -18` | `STRONG_SELL` | `TRIGGER` |

These thresholds must be frozen from executable legacy behavior before porting; do not combine the two mappings into one simplified scale.

The legacy Bulk Scanner uses a different, older `TechnicalEngine`/`AISignalGenerator`. Keep a `bulk-legacy-v1` adapter and its existing sort order until fixtures approve convergence with the canonical single-symbol engine.

## 9. Audit and explanation rules

The answer to “Why this action?” must be reconstructable without a language model.

Every report must show:

- Data sources, market-data time, latest closed candle and staleness.
- Effective engine/rule/config versions and input fingerprint.
- M/W/D/1H/15m bias and the exact conflict/alignment.
- Active zones/order blocks and why they are valid, fresh, retested or invalidated.
- Consolidation and breakout/breakdown lifecycle state.
- Passed, failed, unknown and soft confirmation rules.
- Score before and after every floor/cap.
- Action priority rule, entry condition, invalidation, targets and risk checks.
- Missing credentials/providers/data and how the result was degraded.

Never log or persist provider tokens, OAuth secrets, Telegram credentials or raw authorization headers in evidence or lineage.

## 10. Quantora audit dependencies

No Quantora schema, framework or provider behavior is assumed. Inspect the supplied archive read-only and answer these before implementation.

### Repository/runtime

- Actual frontend/backend layout, runtime versions and reusable package boundaries.
- Existing API/auth/error contracts, background jobs, scheduler, retries, locks, progress and cancellation.
- Caches, configuration loading, secret boundaries, test commands and CI expectations.

### Data model

- Actual ORM/migration framework and current migration heads.
- Exact instrument, candle, index, sector, derivatives, user and preference tables/columns.
- Instrument IDs, aliases, exchange/type lifecycle, universe membership and sector taxonomy.
- Candle precision, timezone, trading-date semantics, uniqueness, indexes and incomplete-bar representation.
- Corporate-action adjustment, provider provenance, revisions, deduplication and source precedence.
- Availability/meaning of volume, delivery percentage, OI, PCR, IV and max pain; especially null-versus-zero.
- Nifty benchmark, sector/index history and All NSE/Nifty 50/F&O universe sources.
- JSON/decimal serialization, report persistence and retention conventions.

### Providers and consumers

- Current NSE, Upstox, yfinance or other adapters, fallback order, rate limits and freshness policy.
- Whether M/W/D/1H/15m are stored, fetched or derived, and their closed-candle guarantees.
- Existing chart series format and route/page that will render the report.
- Watchlist, alert, scanner and user-setting consumers.
- Any broker/execution boundary from which Chart Intelligence must remain isolated.
- Existing theme tokens/components that JOVADO should reuse after parity.

### Audit deliverable

Produce a component matrix: `REUSE`, `ADAPT`, `PORT`, `REPLACE` or `DEFER`, with file/module evidence and a reason. Resolve the legacy `equity`-versus-`prices` SQLite discrepancy from actual Quantora models; copy neither name speculatively.

Suggested APIs are planning names only until that audit:

- `POST /api/v1/chart-intelligence/analyze`
- `GET /api/v1/chart-intelligence/reports/{run_id}`
- `POST /api/v1/chart-intelligence/bulk-jobs`
- `GET /api/v1/chart-intelligence/bulk-jobs/{job_id}`
- `GET /api/v1/chart-intelligence/config`

## 11. Test and golden-data strategy

Use sanitized, fixed fixtures; never commit a live database, account data or credentials.

- Indicator unit tests with hand-calculated values and calculation-specific tolerances.
- M/W/D/1H/15m resampling tests for holidays, partial periods and incomplete candles.
- Structure/BOS/CHOCH, consolidation and exact threshold-boundary tests.
- Support/resistance clustering tests that prevent double-counted confluence.
- Breakout/breakdown tests for wick-only, close-confirmed, pending-15m, retest, failure and invalidation.
- Candlestick tests proving a pattern alone cannot generate an action.
- Order-block tests for origin candle, body/wick mode, fresh, retested and invalidated states on every timeframe.
- Risk tests for inverted/zero stops, weak R:R, gap risk and target selection.
- Rule-manifest tests for ordering, floors, caps and stable evidence IDs.
- Legacy parity fixtures for bullish, bearish, range, support bounce, re-breakout, breakdown and SMC setups.
- Missing/stale benchmark, sector, delivery, F&O and intraday-provider tests.
- Corporate-action, duplicate/revised candle and provider-fallback tests.
- Report snapshot, deterministic-repeatability, single-versus-bulk and stable bulk-order tests.

An intentional difference requires a recorded fixture, old result, new result, reason, reviewer and first engine/rule version. Goldens are not updated merely to silence a failure.

## 12. Build order

1. Audit the supplied Quantora archive and publish the reuse matrix; make no edits to Quantora.
2. Freeze sanitized legacy Smart Analysis, entry-check and SMC golden fixtures.
3. Approve canonical candles, M/W/D/1H/15m sourcing, missingness and adjustment semantics.
4. Implement provider-neutral contracts, normalization, resampling and data-quality gates in the separate JOVADO application.
5. Wrap legacy Smart and SMC engines behind versioned adapters and reach calculation parity.
6. Implement per-timeframe trend/structure, momentum and participation feature contracts.
7. Implement S/R zones, all-timeframe confluence and order-block lifecycle.
8. Implement consolidation plus breakout/breakdown state machines and contextual candles.
9. Implement trade-map priority, actions, targets and risk boundaries.
10. Persist immutable evidence-first reports and expose single-symbol APIs.
11. Add bulk jobs using the frozen universe/as-of/config and legacy compatibility ordering.
12. Connect the JOVADO UI, then Watchlist/Alerts consumers, without UI-side calculations.
13. Approve a new unified rule version only after parity and reviewed difference reports.
14. Consider the separate AI narrative artifact last.

Implementation is ready to start only after the Quantora audit resolves its actual schemas, providers, closed-candle behavior, jobs, auth and integration points.

## 13. Deferred AI Trade Agent

The AI narrative is not part of deterministic parity. When eventually approved, it may read one frozen report and produce a separate schema-bound artifact with a summary, risks, missing-data cautions and citations to evidence IDs.

It must never change or invent a signal, action, score, zone, order block, entry, stop, invalidation, target, R multiple or position size. Record model/provider, prompt version, report fingerprint, time, latency and cost. Model failure must not affect the underlying report.

No generative narrative may be described as a guarantee, personalized investment advice or autonomous execution.
