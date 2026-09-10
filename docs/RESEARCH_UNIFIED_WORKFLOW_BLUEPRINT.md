# JOVADO Research — Unified Symbol Workflow Blueprint

**Status:** Proposed for approval; planning only  
**Date:** 2026-09-08  
**Implementation boundary:** No application code, calculation, database, provider, or legacy Quantora file is changed by this document.

## 1. Goal

Give the trader one dependable workflow for any NSE symbol:

1. Search once.
2. See whether the stock is actionable now, and on which timeframe.
3. Read the chart and exact levels.
4. Verify the decision against trend, delivery/volume, seasonality, F&O, and company context.
5. See an honest unavailable/stale state when an input is missing.

The page should reduce navigation and duplicate answers. It must not simplify away working Quantora or legacy functionality.

### Approved clean-room analysis boundary

The user has explicitly decided that Quantora's derived analysis must **not** become JOVADO's decision engine. Quantora may supply raw-data access, provider adapters, storage knowledge, response transport, and presentation references. JOVADO will freshly define and implement every trend interpretation, verdict, signal, score, setup classification, entry, invalidation, stop, target, and recommendation.

This is a semantic boundary, not only a code-location boundary. Renaming a Quantora signal or wrapping it in a new endpoint does not make it a JOVADO signal.

## 2. Sources inspected

- Active JOVADO repository: `/Users/jaimin/Documents/Codex/2026-09-04/jovado`
- Original Quantora copy source: `/Users/jaimin/Downloads/quantora-main-2`
- Legacy Streamlit source and maps: `/Users/jaimin/Downloads/trading-dashboard-main`
- JOVADO Chart Intelligence blueprint, level-engine docs, migration state, and functional inventory

The active JOVADO Research implementation remains almost identical to Quantora. The meaningful Research-area differences are limited to JOVADO refinements in symbol search, chart-drawing identity/safety, Trend Analyzer behaviour, and a Seasonality presentation detail. The raw-data and UI plumbing should be reused selectively, but the inherited analysis layer must be replaced rather than promoted.

## 3. Current Research audit

### Current route and workflow

- `/research/stock-profile` redirects to `/research/stock-profile/RELIANCE`.
- `/research/stock-profile/[symbol]` server-loads a stock overview.
- The header provides breadcrumb, action buttons, and symbol search.
- The first screen shows price, sector, basic fundamentals, Smart Engine signal, multi-timeframe trend, legacy verdict, chart, technical/trade toggle, and three evidence mini-cards.
- The tab row contains seven labels, but only five are wired:
  - **Working:** Overview, Delivery, Seasonality, F&O data, Corp action
  - **Placeholder:** Technical, News
- Chart Intelligence is a separate `/chart-intelligence?symbol=...` workspace with the newer M/W/D/1H/15m analysis, JOVADO level engine, pullback model, liquidity/order-block context, and professional chart.

### Main usability problem

The data is rich, but the trader receives multiple partially overlapping answers:

- Smart Engine signal and confidence
- legacy daily/weekly verdict
- client-side Decision Box/trade setup
- separate Trend Analyzer result
- separate Chart Intelligence trade map and pullback model

The current layout makes the user decide which answer is authoritative. The unified page should make one newly designed, backend-issued **JOVADO Trade Readiness** result primary. Inherited engines may be retained temporarily behind a parity/debug flag while rebuilding, but they must not appear as user-facing recommendations in the final workflow.

### Current Chart Intelligence dependency warning

The JOVADO Chart Intelligence shell, frozen-candle contracts, closed-candle policy, provider integration, chart, and drawing tools are valuable foundations. Its current advanced report is **not yet clean-room analysis**:

- `backend/app/domains/chart_intelligence/advanced.py` imports Quantora `trend_analyzer` helpers, `SmartSignalEngine`, and `TradeSetupGenerator`.
- `backend/app/domains/chart_intelligence/market_playbook.py` imports Quantora Trend Analyzer utilities.
- Structure, support/resistance proximity, order blocks, liquidity sweeps, consolidation, volume confirmation, ADX/RSI room, velocity, top-down synthesis, and parts of the current playbook therefore still inherit Quantora semantics.

Those outputs can remain available for regression comparison during development, but they cannot be the final JOVADO authority. The new engine must consume the canonical frozen candles directly and own its formulas, thresholds, versions, evidence, and tests.

### Functional gaps against the legacy Research area

The legacy Streamlit Research group also contains:

- All Index exploration
- Market, F&O, and Delivery sector heatmaps
- standalone Seasonality scanner and download workflow
- Backtest runner and data status
- a seven-section Stock Profile including a dedicated Trade Setup section

Quantora/JOVADO already ported much of the single-symbol Stock Profile, but the universe-level heatmap, seasonality scan/download, and backtest workflows are not part of the current single-symbol route. They should remain separate Research tools rather than being crowded into the symbol dossier.

## 4. Reusable frontend inventory

| Capability | Existing module(s) | Disposition | Notes |
|---|---|---|---|
| Symbol route and server load | `frontend/src/app/research/stock-profile/[symbol]/page.tsx` | ADAPT | Keep server entry and 404 behaviour; make a canonical unified route with compatibility redirects. |
| Symbol search | `components/stock-profile/SymbolSearch.tsx`, `chart-intelligence/_components/SymbolWorkspaceSearch.tsx` | MERGE/REUSE | One search control should own navigation, recent symbols, keyboard selection, and suggestion loading. |
| Price/company header | `HeroCard.tsx`, `StatStrip.tsx`, `MarketStatus.tsx` | REUSE | Add source/as-of freshness and live quote state; keep figures tabular. |
| Existing technical overview | `TechnicalOverviewCard.tsx`, `TechnicalSummaryCard.tsx` | VISUAL REFERENCE | Reuse layout patterns only after fields are supplied by the new JOVADO engine. Do not preserve inherited verdict semantics. |
| Existing trade setup view | `TradeSetupCard.tsx`, `TechnicalTradeToggleCard.tsx` | VISUAL REFERENCE ONLY | Browser-owned and inherited trade calculations are not reusable. A future component may render new backend output. |
| Quantora price chart | `PriceChart.tsx`, `ChartRow.tsx`, drawing components | REUSE | Still useful for parity and comparison; share drawing infrastructure. |
| JOVADO professional chart | `chart-intelligence/_components/AnalysisCandlestickChart.tsx` | REUSE | Preferred primary chart; supports M/W/D/1H/15m, indicators, RSI, volume, levels, and drawings. |
| Chart Intelligence workspace | `LiveAnalysisDashboard.tsx`, `LiveMarketPulse.tsx`, `MarketPlaybookPanel.tsx`, `PullbackStrategyPanel.tsx` | REUSE SHELL / REPLACE ANALYSIS | Search, loading, cards, chart placement, and evidence presentation can be recomposed. Inherited criteria/playbook fields must be replaced by new JOVADO contracts. |
| Delivery and volume | `stock-profile/delivery/*` | REUSE RAW SERIES / REBUILD LABELS | Reuse delivery %, volume, and OBV series transport/visuals. Rebuild shock thresholds, accumulation grades, breakout/retracement labels, and recommendations. |
| Seasonality | `stock-profile/seasonality/*` | REUSE RAW HISTORY / REBUILD VERDICT | Reuse monthly-return history and neutral charts/tables. Rebuild bullish/bearish bias, confidence, “best” window, and trade use. |
| F&O context | `stock-profile/fo/*` | REUSE RAW SERIES / REBUILD INTERPRETATION | Reuse OI, change in OI, volume, expiry, strike, PCR inputs, and eligibility state. Rebuild sentiment/buildup/trade conclusions. |
| Corporate context | `stock-profile/corp-action/*` | REUSE/ADAPT | Keep actions, peers, announcements, and industry news; add provider and freshness labels. |
| Trend Analyzer | `frontend/src/app/trend-analyzer`, `components/trend-analyzer/*` | REPLACE | Use only as a parity/reference screen while the new JOVADO analyzer is specified and tested. |
| Theme and shell | `styles/tokens.css`, `layout/ThemeToggle.tsx`, `layout/TopNav.tsx`, `layout/TickerStrip.tsx` | REUSE | All new Research UI must use the existing primitive → semantic → component tokens in both themes. |

## 5. Reusable API and calculation inventory

### Existing single-symbol API

`/api/research/stock-profile/{symbol}` already provides the overview, price, sector, fundamentals, trend, delivery, seasonality, F&O summary, Smart verdict, and legacy verdict.

The same router already exposes:

- chart and Quick Look chart
- Trend Analyzer and cached Smart verdict
- delivery/volume and OBV
- breakout/retracement and candle snapshots
- seasonality detail
- F&O snapshot, OI/price, PCR, buildup, and strike-change history
- dividends/splits, peers, announcements, and industry news

`/api/research/symbols` already powers typed symbol search.

### Existing Chart Intelligence API

`/api/v1/chart-intelligence` already exposes:

- `GET /config`
- `POST /analyze` for frozen deterministic inputs
- `POST /live` for read-only provider-backed analysis
- `POST /quote` for live quote status

The frozen-input contract, closed-candle rules, provider adapters, source/freshness metadata, RSI/volume chart, and drawing infrastructure are reusable foundations. The current advanced criteria, market playbook, pullback decision, liquidity/order-block interpretation, and trade recommendation must be replaced or independently re-derived because they still depend on inherited Quantora analysis.

### Safe reuse: raw data and infrastructure

- canonical symbol lookup and instrument mapping
- frozen candle contracts, provider lineage, completeness, and closed-candle filtering
- Upstox read-only quote/candle retrieval and chunking
- PostgreSQL reads for raw OHLCV/delivery, monthly returns, F&O rows, sectors, symbols, corporate records, and chart drawings
- yfinance/NSE/news fetch adapters, after adding cache/freshness/error evidence
- chart-series transport, raw tables, charts, neutral formatting, loading/error shells, and drawing persistence
- indicator primitives only after JOVADO formulas are specified and covered by independent tests

### Fresh JOVADO implementation required

- multi-timeframe trend and market regime
- support/resistance selection, quality, confluence, lifecycle, and invalidation
- market structure, BOS/CHOCH, order blocks, imbalance/FVG, liquidity sweeps, and price location
- candle-pattern context and confirmation
- delivery/volume accumulation interpretation
- seasonality bias/confidence and its permitted role in a trade
- F&O buildup/sentiment/trade interpretation
- composite evidence, verdict, signal, setup phase, recommended timeframe, entry, stop, targets, R:R, and risk gates
- all user-facing reasons, warnings, and recommendation language

### Do not reuse as authority

- `frontend/src/lib/decisionBox.ts` calculations: trade direction, entry, stop, target, and alternative scenario belong in a versioned backend report.
- all `backend/app/engines/research/trend_analyzer.py`, `legacy_verdict.py`, and `smart_engine/*` derived answers
- Chart Intelligence advanced/playbook outputs that call those inherited engines
- inherited delivery, seasonality, F&O, breakout/retest, or candlestick labels when they express a trading conclusion rather than raw/descriptive data
- request-time provider calls without structured source/freshness/error evidence
- duplicate visual verdicts that appear equally authoritative
- placeholder Technical/News tabs that only show “coming soon”

## 6. Proposed information architecture

### Canonical route

Recommended canonical URL:

`/research/[symbol]`

Compatibility redirects should preserve:

- `/research/stock-profile`
- `/research/stock-profile/[symbol]`
- `/chart-intelligence?symbol=[symbol]`

The URL should preserve the selected symbol, evidence section, and chart timeframe so refresh/back/share behaviour stays predictable.

### Page reading order

1. **Sticky symbol command bar**
   - symbol search, exchange, current/last price, market/live status, data-through timestamp, refresh
2. **Trade Readiness**
   - `ACTIONABLE`, `WAIT`, or `AVOID`
   - recommended timeframe
   - setup phase: support pullback, liquidity-sweep confirmation, breakout retest, trend continuation, or no setup
   - entry trigger, invalidation, stop, target ladder, and risk/reward only when confirmed
3. **Timeframe map**
   - Monthly, Weekly, Daily, 1H, 15m cards
   - each card states trend, location, valid buy/support zone, resistance/target, invalidation, quality, and recommendation
4. **Professional chart**
   - selected timeframe opens directly below the cards
   - JOVADO levels, RSI 60/40, volume/volume MA, indicator toggles, drawings, hover OHLCV
5. **Why this answer**
   - short evidence checklist: higher-timeframe alignment, support quality, liquidity event, candle confirmation, volume/delivery, room to resistance, data quality
6. **Evidence tabs**
   - Price & Trend
   - Delivery & Volume
   - Seasonality
   - F&O
   - Company & News
7. **Deep-dive actions**
   - full new JOVADO Analyzer evidence
   - compare symbol
   - add to watchlist/journal when those JOVADO domains are reconciled

## 7. Compact wireframe

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ Research  [ Search NSE symbol… ]  RADHIKAJWE  ₹…  LIVE/EOD  Data through … │
├──────────────────────────────────────────────────────────────────────────────┤
│ TRADE READINESS: WAIT / ACTIONABLE / AVOID                                  │
│ Best timeframe: 1H pullback │ Trigger … │ Invalidation … │ SL … │ T1/T2 …  │
│ Reason: Weekly uptrend + Daily support; waiting for 1H sweep close          │
├──────────────────────────────────────────────────────────────────────────────┤
│ [1M]          [1W]          [1D]          [1H]          [15m]               │
│ trend/zone    trend/zone    trend/zone    entry state   timing state         │
├──────────────────────────────────────────────────────────────────────────────┤
│ PROFESSIONAL CHART                                  │ WHY THIS ANSWER         │
│ candles + levels + RSI + volume + drawings          │ ✓ HTF support          │
│                                                     │ ✓ trend alignment      │
│                                                     │ ○ candle confirmation  │
│                                                     │ ! nearby resistance    │
├──────────────────────────────────────────────────────────────────────────────┤
│ Price & Trend | Delivery & Volume | Seasonality | F&O | Company & News      │
│ selected evidence panel (secondary detail; lazy loaded)                     │
└──────────────────────────────────────────────────────────────────────────────┘
```

On compact screens, this becomes one vertical reading order. Timeframe cards scroll/wrap without hiding labels; the chart precedes the evidence checklist; evidence tabs become a labelled select/accordion. No critical meaning relies on colour alone.

## 8. Proposed data flow

```text
Symbol search
   └─ canonical symbol identity
       ├─ canonical frozen/live market snapshot ── raw inputs
       ├─ new JOVADO Research Engine ───────────── primary Trade Readiness
       ├─ Stock Profile raw overview ───────────── price/company/evidence summary
       └─ lazy evidence endpoints
           ├─ delivery / OBV / snapshots
           ├─ seasonality
           ├─ F&O
           └─ corporate actions / news
```

Recommended future API composition:

- Add one backend-owned `GET /api/v1/research/{symbol}/summary` or equivalent server composition layer.
- It should reference existing raw-data services but call only the new JOVADO analysis contracts for derived answers.
- It should return one request ID, canonical symbol, data-through time, source/freshness/completeness per section, primary trade readiness, and links/keys for lazy evidence.
- Below-the-fold evidence should load only when opened, with reserved skeleton space and section-specific retry/error states.
- A provider failure should degrade only its section unless it invalidates the primary decision.

## 9. Data dependencies and honest fallback states

| Dependency | Current use | Credential/local-data dependency | Required UI behaviour |
|---|---|---|---|
| PostgreSQL `india.prices` | daily OHLCV, delivery, chart history, trends | Migrated/loaded market database required | Show latest date and completeness; no result if symbol history is absent. |
| `india.nse_symbols`, `india.sectors` | search, company name, sector/industry, peers | Instrument master and sector mapping required | Merge with Upstox instrument master; label unknown sector instead of guessing. |
| `india.monthly_returns` | seasonality and Nifty-relative seasonality | Historical monthly table required | Section unavailable when history is insufficient; do not convert missing data to zero. |
| `india.fo_candles` | legacy 1H/15m and intraday action levels | Historically covers mainly F&O symbols | Prefer canonical Upstox Chart Intelligence coverage; clearly flag legacy coverage gaps. |
| `india.fo_oi` | futures/options/PCR/max pain/rollover evidence | NSE F&O dataset required; non-F&O is normal | Show “Not F&O eligible” separately from “F&O data unavailable/stale.” |
| Smart verdict cache | Temporary parity comparison only | price history and cache compute required | Hide from the final trader workflow; never substitute it for JOVADO readiness. |
| Upstox | live quote and closed M/W/D/1H/15m candles | Valid OAuth token/instrument mapping | Read-only; show connected, delayed/stale, or unavailable. Never use an incomplete candle as confirmed evidence. |
| yfinance | fundamentals, dividends/splits, some index/sector fallbacks | External network; no user credential | Cache, label source/time, and degrade the individual field/section on failure. |
| NSE endpoints | corporate announcements and some market data flows | External network/session behaviour | Show official-source badge and fetch time; retry without blocking core research. |
| Google News RSS | company/industry news | External provider/terms/network | Treat as context, never a trading signal; show source and publication time. |
| Legacy SQLite `data/nse.db` | source for unported history/workflows | Private local file; not connected to JOVADO | No direct live connection without separate approved read-only reconciliation/import. |

## 10. Decision hierarchy

Recommended hierarchy:

1. **Primary:** a newly specified and independently implemented JOVADO Research Engine using confirmed closed candles and explicit missing inputs.
2. **Confirmation evidence:** raw/descriptive delivery/volume, seasonality, F&O, price, and corporate context interpreted only by approved JOVADO rules.
3. **Development-only parity:** Quantora Trend Analyzer, Smart Engine, legacy verdict, and current compatibility playbook remain outside the final user-facing recommendation.

If mandatory confirmation is missing, the primary answer remains `WAIT`. Supporting evidence may explain why, but must not promote the trade.

## 11. Proposed migration phases

### Phase R0 — approval and fixtures

- Approve the three product decisions below.
- Freeze representative outputs for RELIANCE, RADHIKAJWE, DEEPINDS, PRABHA, and one non-F&O/limited-history symbol.
- Record current Quantora/Stock Profile/Smart/Trend/Chart Intelligence outputs only as mismatch evidence and regression references; they are not expected truth.
- Approve new JOVADO calculation definitions and frozen expected outcomes before implementation.

### Phase R1 — unified shell, no calculation changes

- Add canonical Research routing and compatibility redirects.
- Rehome only reusable Chart Intelligence shell/chart/data-status components into a shared feature boundary.
- Build sticky search/header, loading/error shells, and stable responsive layout using existing tokens.

### Phase R2 — one primary summary

- Implement the new JOVADO analysis domain over frozen canonical inputs, without importing Quantora analyzers.
- Add backend summary composition with lineage/freshness and new engine-version fields.
- Render the new JOVADO Trade Readiness and timeframe map as primary.
- Keep Smart/legacy/compatibility outputs in test/debug fixtures only, not the trader page.

### Phase R3 — evidence consolidation

- Reuse neutral Delivery, Seasonality, F&O, and Corporate data views behind five evidence tabs; build the JOVADO trend/structure view from the new engine contract.
- Remove unwired duplicate tab labels only after their useful content is mapped.
- Preserve deep links and state on refresh/back navigation.

### Phase R4 — parity and research tools

- Keep Indices as a dedicated route.
- Plan separate Research tools for sector heatmaps, seasonality scanner/download, and backtest rather than placing them inside the symbol dossier.

### Phase R5 — verification

- Backend contract/fixture tests for the summary and failure states.
- Frontend loading, unavailable, deep-link, keyboard, theme, and responsive tests.
- Visual QA in dark and light modes at 390, 768, 1024, and 1440+ widths.

### Phase R6 — scanner reconciliation and candidate funnel

- Inventory every existing JOVADO/legacy/external scanner, its rules, schedule, source data, output fields, freshness, and coverage.
- Normalize every scanner hit into one versioned candidate contract while retaining the original scanner/run provenance.
- Rebuild or independently approve scanner calculations that express derived trading logic; do not promote inherited Quantora/legacy scan labels into JOVADO recommendations.
- De-duplicate symbols and correlated scanner families, then run each unique candidate through the same canonical Research Engine and risk gates.
- Persist the daily candidate/watchlist snapshot, rejection reasons, and changes from the prior run.

### Phase R7 — Daily Command Center and live alerting

- Build the morning action board from the verified candidate funnel.
- Monitor only retained candidates during the session, evaluating meaningful level events and approved closed-candle triggers.
- Connect the resulting setup events to Telegram after message-policy and delivery-safety validation.
- Add post-market review, next-session carry-forward/expiry, journal handoff, and worker/provider health.

## 12. Acceptance criteria

- One symbol search changes every Research section consistently.
- The first viewport answers: act/wait/avoid, timeframe, trigger, invalidation, stop, targets, and why.
- No two panels appear to issue competing primary recommendations.
- All prices and decisions expose as-of/source/freshness/completeness.
- Missing provider data is explicit and never replaced by synthetic values.
- Existing raw-data access and chart infrastructure remain intact; inherited calculations are not treated as product truth.
- Scanner hits are de-duplicated by canonical instrument, retain source/run provenance, and are never presented as confirmed trades before full JOVADO validation.
- The morning board clearly separates actionable, waiting, and rejected candidates and explains the next required action for each retained symbol.
- Refresh/restart does not duplicate candidates or Telegram events, and stale scanner/provider data cannot appear as a live opportunity.
- Dark and light themes use only the central token system.
- Keyboard navigation, visible focus, semantic statuses, responsive charts, and non-colour status labels are retained.

## 13. Raw-data readiness cross-check

### Verified legacy raw-data coverage on 2026-09-08

The private legacy SQLite database was inspected read-only at:

`/Users/jaimin/Downloads/JAIMIN PYTHON/scanner and delivery data/data/nse.db`

| Dataset | Rows | Symbol coverage | Latest record | Readiness |
|---|---:|---:|---|---|
| Daily price/OHLCV/delivery | 3,361,528 | 3,372 | 2026-09-07 | Strong raw foundation; 3,371 symbols have some delivery data, but only 2,652 have delivery on the latest stored day. |
| `hourly_prices` | 1,020,993 | 208 | 2026-07-31 | Too stale and narrow to be the canonical intraday source. |
| `fo_candles` | 891,195 | 219 total; 214 with 1H and 15m | 2026-09-07 | Useful legacy F&O history, not full cash-market coverage. |
| Monthly returns | 216,730 | 2,201 total; 2,194 overlapping price symbols | 2026-09 | Useful, but incomplete for the 3,372-symbol price universe. |
| F&O OI | 4,199,117 | 224 | 2026-09-04 | Strong raw F&O table for eligible symbols; expected unavailable state for cash-only stocks. |
| Backtest prices | 2,546,445 | 2,490 | 2026-06-08 | Historical coverage exists but is stale for current validation. |
| Index prices | 100,626 | 52 | 2026-08-05 | Benchmark universe exists but requires a fresh canonical feed before relative-strength/regime decisions. |
| FII/DII | 50 | market-level | 2026-09-07 | Available as context, not a single-stock trigger. |
| Sector mapping | 2,537 | 2,537 | n/a | 835 price symbols have no mapped sector. |
| NSE symbol master | 2,565 | 2,546 overlapping price symbols | fetched 2026-08-17 | Requires canonical alias/instrument reconciliation with the 3,372-symbol price universe. |

Sample-symbol checks:

- `DEEPINDS`: 1,333 daily rows through 2026-09-07, 1,331 delivery rows, 64 seasonality months, sector/master present.
- `HDFCBANK`: 1,754 daily rows through 2026-09-07, 1,752 delivery rows, 119 seasonality months, 1H/15m F&O candles, and F&O OI through 2026-09-04.
- `RADHIKAJWE`: 1,035 daily rows through 2026-09-07, 972 delivery rows, 49 seasonality months, sector/master present; no legacy F&O intraday/OI coverage.
- `PRABHA`: 376 daily rows through 2026-09-07 and 366 delivery rows, but no monthly-return history; no legacy F&O intraday/OI coverage.

Upstox API key, secret, and access-token fields are configured locally without exposing their values. The JOVADO API and PostgreSQL services were offline during this audit, and Docker access was unavailable, so current token validity and PostgreSQL row-for-row migration coverage were **not** reverified in this pass. Earlier credentialed Chart Intelligence checks proved read-only Upstox candle retrieval, but runtime readiness must be checked again when the stack is started.

### Can the finished Python system answer the complete stock question?

Yes—after the modules below are built and validated, one orchestrator can accept a symbol and return a complete evidence report:

| Trader question | Required JOVADO owner |
|---|---|
| What data is being used and through when? | snapshot, lineage, completeness, and freshness validation |
| What are Monthly/Weekly/Daily/1H/15m trends? | new `trend.py` |
| What is the current structure and bias? | swings, structure, BOS/CHOCH |
| Where are valid support/resistance and invalidation? | new support/resistance lifecycle |
| Is there a liquidity sweep, order block, or imbalance? | new liquidity, order-block, and FVG modules |
| Is the candle confirmation valid and at the correct location? | new candlestick-context module |
| Do delivery/volume confirm or contradict? | new interpretation over raw delivery/volume |
| Does seasonality add context? | new interpretation over raw monthly returns |
| Does F&O positioning add context? | new interpretation over raw OI/options rows |
| Is the stock outperforming its index/sector, and what is the market regime? | fresh benchmark series plus relative-strength/regime modules |
| Should the trader act now, wait, or avoid? | setup gates plus readiness module |
| Which timeframe is appropriate? | top-down alignment and setup-stage module |
| What are entry, invalidation, SL, targets, and R:R? | risk and structural-target modules |
| Why did the system decide this? | evidence IDs, reasons, failed gates, and module versions |

### Still missing before “complete answer” can be trusted

1. **Canonical instrument identity:** reconcile price symbols, NSE master, sector mapping, and Upstox keys; aliases/name changes must not split one security.
2. **One canonical market snapshot:** shared as-of time, complete closed candles, holiday/session calendar, adjustment policy, duplicates/gaps, and source precedence.
3. **Fresh benchmark data:** Nifty/sector histories cannot remain stale if market regime and relative strength influence a trade.
4. **Coverage policy:** define honest degradation for missing seasonality, delivery, sector, intraday, F&O, fundamentals, or news.
5. **Event-risk layer:** upcoming results, splits/bonuses, major corporate announcements, and abnormal gap risk should warn or block a setup when applicable.
6. **Risk profile:** account capital, maximum risk per trade, liquidity/slippage floor, gap buffer, and position-sizing policy are needed for actionable quantity—not merely chart levels.
7. **Independent validation:** frozen examples, edge cases, walk-forward/backtest checks, and human chart review are required for every module. Old Quantora output is not the expected answer.
8. **Trade lifecycle:** entry monitoring, invalidation, partial targets, and the user's Daily-close trailing rule are a separate post-entry phase after pre-trade readiness works.

The target is a complete, auditable decision-support answer—not a guarantee that a trade will succeed. When the evidence is incomplete or conflicting, the complete answer is legitimately `WAIT` or `AVOID`.

## 14. Confirmed Anchor + Developing Pulse policy

Every timeframe must expose two clearly separated states so current movement is visible without introducing look-ahead or false confirmation.

| Timeframe | Confirmed anchor | Developing pulse |
|---|---|---|
| Monthly | Last completed calendar month's final trading-session close | Current month from its first session through the latest live/closed lower-timeframe bar |
| Weekly | Last Friday/session-adjusted weekly close | Current week from Monday/first session through the latest live/closed lower-timeframe bar |
| Daily | Previous completed market-session close | Today's open, high/low so far, live/last price, and elapsed-session volume |
| 1H | Last completed one-hour candle | Current forming one-hour candle |
| 15m | Last completed 15-minute candle | Current forming 15-minute candle |

Required contract fields per timeframe:

```text
confirmed_series
confirmed_through
developing_candle
developing_as_of
completion_ratio
sessions_elapsed
status = CONFIRMED | DEVELOPING | STALE | INSUFFICIENT_DATA
provisional_events[]
confirmed_events[]
```

### Decision rules

1. Confirmed candles alone may confirm trend reversal, BOS/CHOCH, breakout/breakdown, level invalidation, or candlestick patterns for their own timeframe.
2. A developing candle may show touch, rejection-in-progress, sweep-in-progress, distance to a level, and provisional breakout pressure, but every such label must say `DEVELOPING`.
3. Monday-to-Thursday movement is therefore visible in the developing Weekly candle while the last Friday candle remains the official Weekly structural anchor.
4. Current-month movement is visible in the developing Monthly candle while the previous month remains the official Monthly structural anchor.
5. Today's first 15–30 minutes are visible in the developing Daily candle and closed 15m candles. Early entries must be triggered by an approved closed lower-timeframe rule, not by pretending the Daily candle has closed.
6. A valid closed 15m/1H confirmation at a confirmed Monthly/Weekly/Daily support may permit an explicitly labelled **early lower-timeframe entry** before the higher-timeframe candle closes.
7. If a setup requires Weekly-close or Daily-close confirmation, the system must continue to return `WAIT` until that close occurs.
8. A protective hard stop/invalidation remains actionable immediately; it does not wait for a higher-timeframe close unless the approved strategy explicitly defines close-based invalidation.

### Partial-period volume rule

Raw partial volume must never be compared directly with a completed Daily/Weekly/Monthly average. The new volume module should use time-normalized comparisons:

- intraday: volume so far versus the historical expected volume by the same time of day;
- weekly: volume so far versus expected volume after the same number of sessions;
- monthly: volume so far versus expected volume after the same number of trading sessions.

This policy captures live momentum without allowing a half-finished period to masquerade as a confirmed candle.

### Optional later enhancement

If the user wants the first 15–30 minute move classified separately, add a dedicated **Opening Range / Opening Drive** context module after the core 15m rules are stable. It should not be hidden inside `trend.py` or the Daily candle logic.

## 15. Proposed modular Python architecture

The new JOVADO analysis should use **one market concept per focused Python module**, with a thin orchestrator composing their typed results. This gives each concept an independent test and version, prevents mixed thresholds, and lets a future page/scanner reuse only the evidence it needs.

Recommended package boundary:

```text
backend/app/domains/research_v2/
├── contracts.py                 # immutable input/output evidence contracts
├── config.py                    # approved thresholds; no hidden magic numbers
├── versions.py                  # module/rule-set versions
├── snapshot.py                  # validates canonical frozen M/W/D/1H/15m input
│
├── indicators/
│   ├── atr.py
│   ├── ema.py
│   ├── rsi.py
│   ├── adx.py
│   └── volume.py
│
├── structure/
│   ├── swings.py                # confirmed swing highs/lows only
│   ├── trend.py                 # trend state; consumes candles/indicators
│   ├── support_resistance.py    # zones, strength, tests, invalidation
│   ├── bos_choch.py             # break/character-change events
│   ├── order_blocks.py          # creation, retest, mitigation, invalidation
│   ├── imbalance.py             # FVG/imbalance lifecycle
│   ├── liquidity.py             # pools, sweeps, reclaim/acceptance
│   ├── candle_formations.py     # raw closed-candle anatomy and pattern facts
│   └── candle_confirmation.py   # context, activation, invalidation and expiry
│
├── context/
│   ├── delivery.py              # new interpretation over raw delivery series
│   ├── seasonality.py           # new interpretation over monthly-return history
│   ├── fno.py                   # new interpretation over raw F&O rows
│   └── relative_strength.py     # stock/index/sector comparison
│
├── setups/
│   ├── pullback.py              # first approved strategy model
│   ├── breakout_retest.py       # later, separately approved
│   └── counter_trend.py         # later, separately approved
│
├── decision/
│   ├── readiness.py             # ACTIONABLE / WAIT / AVOID
│   ├── risk.py                  # entry, invalidation, stop and sizing rules
│   ├── targets.py               # structural target ladder
│   └── trade_plan.py            # composes approved setup + risk output
│
└── engine.py                    # orchestration only; no formulas or thresholds
```

Tests should mirror the package:

```text
backend/tests/research_v2/
├── fixtures/                    # frozen candles/raw context and expected evidence
├── test_trend.py
├── test_support_resistance.py
├── test_bos_choch.py
├── test_order_blocks.py
├── test_liquidity.py
├── test_pullback.py
└── test_trade_plan.py
```

### Dependency direction

```text
raw providers/database
        ↓
canonical frozen snapshot
        ↓
indicator + swing facts
        ↓
trend / S-R / BOS-CHOCH / OB / FVG / liquidity / candle context
        ↓
delivery / seasonality / F&O / relative-strength context
        ↓
one approved setup model
        ↓
risk + targets
        ↓
Trade Readiness and final trade plan
```

Dependencies must flow only downward. For example, `liquidity.py` may consume confirmed swings and zones, but it must not import `trade_plan.py`. `trend.py` must not call Upstox. `support_resistance.py` must not issue a BUY signal. This prevents circular logic and makes each output reusable.

### Module contract

Every analysis module should:

1. Accept canonical, already-closed candles and explicitly supplied context.
2. Be deterministic and free of network/database calls.
3. Return typed evidence containing status, timeframe, observed values, source candle IDs/times, confidence/quality inputs, invalidation where relevant, warnings, and module version.
4. Return `INSUFFICIENT_DATA` rather than inventing a value.
5. Keep thresholds in a reviewed versioned config, not scattered constants.
6. Have independent frozen-fixture tests for success, failure, edge, and incomplete-candle cases.

### Recommended build order

Do not build every file and then test the whole stack at the end. Finish and approve one vertical calculation at a time:

1. contracts, frozen snapshot, indicator primitives, and swings
2. trend
3. support/resistance and level lifecycle
4. BOS/CHOCH and market structure
5. liquidity sweep and reclaim
6. order blocks and imbalance/FVG
7. candle confirmation and location
8. delivery, seasonality, F&O, and relative-strength context
9. the first pullback setup
10. risk, targets, Trade Readiness, and final orchestrator

Each step should produce its own human-readable evidence sample and pass tests before the next decision-maker is connected. The UI should be designed against approved contracts only after this analysis foundation is stable.

## 16. Event-driven alerts and Telegram integration

Telegram must be designed as a consumer of approved JOVADO decisions, not called directly from `trend.py`, `liquidity.py`, `pullback.py`, or any other analysis module. This separation allows the same verified setup to power the Research page, scanners, Telegram, journal, and a future mobile channel without duplicating or changing the trading rules.

### Required event pipeline

```text
Upstox live/closed candles + canonical stored history
        ↓
canonical versioned market snapshot
        ↓
deterministic JOVADO analysis modules
        ↓
setup lifecycle evaluator
        ↓
immutable setup event
        ↓
notification dispatcher
        ↓
Telegram adapter ── delivery receipt/error log
```

Analysis modules return evidence only. The setup evaluator decides whether evidence has caused a genuine state transition. The notification dispatcher applies the user's subscription, cooldown, market-hours, and message policies. The Telegram adapter only formats and delivers an already-approved event; it never calculates a level or turns `WAIT` into a trade.

### Setup lifecycle

| State/event | Meaning | Recommended Telegram behaviour |
|---|---|---|
| `DISCOVERED` | Broad scan found a symbol matching the higher-timeframe strategy universe. | Keep in the application by default; do not message every discovery. |
| `WATCHING` | Price is approaching or interacting with an approved Monthly/Weekly/Daily zone. | Optional early heads-up for subscribed symbols. |
| `ARMED` | HTF context is valid and the exact lower-timeframe trigger is nearly ready, but the required candle has not closed. | Send one preparation alert with the missing confirmation clearly stated. |
| `CONFIRMED` | The approved closed 15m/1H trigger passed while the HTF setup remained valid. | Send the actionable plan: entry/entry zone, timeframe, invalidation, SL, targets, R:R, and expiry. |
| `ACTIVE` | The trader has acknowledged/recorded entry, or an approved paper-tracking policy has started. | Track only after explicit policy; an alert is not proof that the user entered. |
| `TARGET_1`, `TARGET_2` | A planned structural target was reached. | Send target update and the approved stop/trailing action. |
| `TRAIL_UPDATE` | A confirmed Daily-close or other approved rule changes the protective level. | Send old stop, new stop, evidence, and effective candle close. |
| `STOP_HIT`, `INVALIDATED` | Price hit the hard stop or the setup lost validity before/after entry. | Send immediately with the exact invalidating event. |
| `EXPIRED`, `CANCELLED`, `DATA_STALE` | Entry window elapsed, user/system cancelled, or reliable evaluation is no longer possible. | Close the alert lifecycle; never silently retain an old entry level. |
| `CLOSED` | Trade tracking has ended after exit/target/manual close. | Send a final lifecycle summary when tracking was active. |

State transitions must use the same Confirmed Anchor + Developing Pulse rules as the Research page. A developing candle may move a setup to `WATCHING` or `ARMED`; only the approved closed-candle rule may produce `CONFIRMED`. Hard-stop or safety invalidation remains immediate where the strategy contract says so.

### Persistent contracts

The database should hold at least these versioned records:

- `analysis_runs`: snapshot ID, symbol, as-of time, data lineage/freshness, engine/module versions, and run result.
- `setup_candidates`: stable setup ID, strategy/version, side, context/trigger timeframes, current state, created/updated/expiry times, and latest approved trade-plan version.
- `setup_events`: append-only state transitions with evidence references and an idempotency key.
- `alert_subscriptions`: recipient/channel, symbol universe, strategies, timeframes, event types, market-hours policy, cooldown, language, and enabled state.
- `notification_deliveries`: event/channel/recipient, attempt number, sent/failed state, provider message ID, timestamps, and redacted error.
- `trade_tracking`: optional acknowledgement/entry/quantity/partial exits/trailing/close record; kept separate because an alert does not mean a trade was taken.

Every alert-worthy event must have a deterministic idempotency key such as:

```text
setup_id + setup_version + event_type + confirming_candle_id
```

The dispatcher must enforce a unique delivery for that key and recipient. This prevents duplicate Telegram messages after refreshes, worker retries, provider reconnects, or application restarts.

### Canonical alert payload

Every event should be complete enough to render consistently in the UI and Telegram:

```text
event_id, setup_id, setup_version, strategy_version
symbol, exchange, company_name, side, state
context_timeframes, trigger_timeframe, confirming_candle_time
market_price, price_as_of, data_source, freshness/completeness
setup_type, HTF zone, exact trigger rule and trigger level
entry type, entry zone/range, entry expiry
invalidation rule/level, stop-loss, risk distance
target ladder, reward:risk at each target
evidence passed, evidence pending, warnings/failed gates
next evaluation time/action
deep link to the exact JOVADO Research symbol/setup
```

If quantity is included later, it must be calculated from an explicit risk profile (capital, maximum risk per trade, lot size, liquidity/slippage and gap buffer). Until that policy exists, the alert must show levels and risk distance but not invent a position size.

### Live evaluation without Telegram spam

- Use the Upstox live stream/quote feed for price awareness and a durable scheduler/worker for candle-close evaluation.
- Monitor price crosses continuously only for already `WATCHING`/`ARMED` setups; do not re-run the entire NSE universe on every tick.
- Evaluate 15m and 1H confirmation at their approved candle close; promote Daily/Weekly/Monthly anchors only after their session-adjusted close.
- Run broader universe discovery on a controlled schedule and prioritize the user's watchlist/shortlist first.
- Persist the last processed candle and setup state so a restart resumes safely.
- Notify on meaningful state transitions, not every price tick or repeated unchanged calculation.
- If the quote/candle source becomes stale or incomplete, emit `DATA_STALE` where necessary instead of sending an old entry as live.

### Telegram transport and security

- Store the bot token in an environment secret/secret manager, never in source code, browser storage, plaintext database fields, screenshots, or logs.
- Treat chat/group IDs as protected configuration and keep delivery logs free of credentials.
- Use bounded retries with exponential backoff, Telegram rate-limit handling, timeout handling, and a dead-letter/manual retry state.
- Record Telegram's provider message ID so later target/trailing updates can reply to or update the original setup thread without losing the audit trail.
- Keep message delivery asynchronous: a Telegram outage must not block market analysis or corrupt setup state.
- Phase one is decision support only: no broker order placement and no assumption that a Telegram recipient entered the trade.

### Recommended first Telegram policy

1. Scan the user's watchlist/shortlist first; expand to a controlled NSE universe after load and false-positive validation.
2. Send `ARMED`, `CONFIRMED`, `INVALIDATED`/`STOP_HIT`, target, trail, stale, and final close events. Keep broad `DISCOVERED` events inside JOVADO.
3. Use the user's preferred pullback strategy first: valid Monthly/Weekly/Daily support in an HTF uptrend, followed by a confirmed 1H liquidity-sweep/reclaim candle. Add 15m alerts only as a separately approved faster trigger.
4. Show English market labels and levels with a short Gujarati explanation unless the user selects a different message language.
5. Require manual `I entered` acknowledgement before personal trade tracking starts; keep unacknowledged setup monitoring separate.
6. Never auto-place an Upstox order during this phase.

### Legacy Telegram disposition

The legacy Streamlit project's `telegram_alerts.py`, `tabs/alerts.py`, and `scanner/telegram_notify.py` demonstrate useful transport, test-message, simple condition, and sent-log concepts. They must not be copied as the final architecture: the legacy design stores token/chat configuration in plaintext SQLite, performs direct Telegram calls from alert logic, relies on manual/EOD checks, and has no durable multi-stage setup lifecycle, idempotency, retry queue, or live closed-candle worker.

Safe reuse is limited to Telegram Bot API transport knowledge and neutral message/log field ideas. JOVADO must freshly implement the event, security, subscription, dispatch, and setup-state layers above.

### Details to confirm before the alert implementation phase

The analysis modules can be built before these are answered, because the contracts above keep notification preferences outside calculation logic. Before enabling real Telegram delivery, confirm:

1. **Universe:** only watchlist/shortlist, selected scanners, or a controlled all-NSE scan.
2. **Recipients:** one private chat, one group, or multiple recipients with separate subscriptions.
3. **Language:** Gujarati, English, or mixed Gujarati explanation with English trading terms.
4. **Events:** preparation (`WATCHING`/`ARMED`), confirmed entry, invalidation, targets, trailing, and close—which ones should message.
5. **Trigger speed:** closed 1H only for the first strategy, or optional closed 15m confirmation too.
6. **Tracking:** manual acknowledgement of entry versus automatic paper tracking; live broker execution remains out of scope unless separately authorized later.
7. **Risk profile:** capital basis, maximum risk per trade, lot/quantity rules, slippage/gap buffer, target partials, and exact Daily-close trailing rule.
8. **Schedule:** market hours only, pre-market/end-of-day summaries, holidays, cooldown, and alert expiry.

## 17. Scanner funnel and Daily Command Center

The final product should turn all approved scanner outputs into one daily operating workflow. The existing Scan Hub already aggregates the latest results from 21 scanner tables and keeps a secondary by-scanner view. That is a useful ingestion and provenance foundation, but its current `Matched X / 21` count is not entry quality and must not become a trading score.

Several scanners can express the same underlying condition—for example two EMA/pullback variants—so counting them as independent confirmation would overstate confidence. A scanner hit means only **“inspect this candidate”**. The new JOVADO engine remains the sole authority for trend, levels, setup validity, entry, risk, targets, and actionability.

### Scanner inventory currently visible in JOVADO

The existing Scan Hub lists:

- 21-Day Consolidation, Weekly VCP, Daily VCP, RVB Breakout, and 3-Week Tight Base
- Inside Bar, Shoot Demand, Daily Breakout, 20 EMA, and 3-Week Tight Close
- Cup Pattern, Setup, Shortlist, CSS, Industry Strong, and PPC
- Big Movers, S/R Swing Wave, Bullish Swing, IPO, and 20 EMA (Chartink)
- Multi-TF Scanner as an additional planned/folded-in tile

Pattern and Staircase result tables also exist in the audited database surface and must be reconciled in the final scanner registry even if they are not currently part of the 21-feed All Matches aggregation. Other private/external scanner outputs supplied later should enter through the same adapter contract, not a separate recommendation path.

### Canonical candidate funnel

```text
all scanner runs / imported scanner files / approved custom scans
        ↓
normalized scanner hits with source + ruleset + as-of/run ID
        ↓
canonical instrument identity and same-session freshness check
        ↓
one symbol row with all hit provenance (duplicates merged)
        ↓
correlated scanner-family de-duplication
        ↓
full JOVADO M/W/D/1H/15m analysis
        ↓
strategy eligibility + event risk + liquidity/slippage + R:R gates
        ↓
transparent priority ordering and action bucket
        ↓
Daily Command Center watchlist
        ↓
live WATCHING / ARMED / CONFIRMED lifecycle and Telegram events
```

Scanner ingestion must never call the trade-plan modules with its own candles or thresholds. It supplies a symbol candidate; the canonical snapshot service supplies the data used by every JOVADO module.

### Normalized scanner-hit contract

Every scanner adapter should return at least:

```text
scanner_id, scanner_name, scanner_family, scanner_version
run_id, scheduled_for, started_at, completed_at, run_status
source/provider, source_as_of, market_session, freshness_status
canonical_instrument_id, exchange, symbol
raw_match_fields, scanner_reason, source_rank_if_any
imported_or_native, data_quality_warnings
```

`scanner_family` is required so related scans such as EMA pullback variants, consolidation/base variants, or breakout variants do not receive artificial multiple-vote confidence. Original scanner names and raw match fields remain visible as provenance.

### Scanner registry and persistent records

Recommended records:

- `scanner_definitions`: stable ID, family, native/imported status, owner, version, schedule, required datasets, and enabled state.
- `scanner_runs`: run lifecycle, intended/as-of session, counts, duration, data freshness, version, and failure details.
- `scanner_hits`: append-only hit per run/instrument with original raw fields and source reason.
- `candidate_snapshots`: de-duplicated symbol candidate set and scanner provenance for a specific market session.
- `candidate_evaluations`: immutable JOVADO analysis/run reference, passed/failed gates, bucket, priority factors, next action, and expiry.
- `daily_watchlist_entries`: the morning board snapshot, intraday state, carry-forward policy, and link to its setup lifecycle.

Do not overwrite yesterday's list. Immutable daily snapshots are necessary to answer what the system knew that morning, how the candidate changed intraday, and why it was promoted or rejected.

### Daily action buckets

The default morning board should be symbol-first and use clear buckets rather than one unexplained score:

1. **READY / CONFIRMED:** an approved closed-candle trigger is already valid and the entry window has not expired.
2. **ARMED — WAIT FOR TRIGGER:** HTF trend/support and risk gates pass; exact 1H/15m confirmation is still pending.
3. **WAIT AT SUPPORT / PULLBACK:** preferred long candidate, but price has not yet reached the valid Monthly/Weekly/Daily support or pullback zone.
4. **BREAKOUT RETEST WATCH:** breakout is confirmed but chase-entry is rejected; show the valid retest zone and expiry. This remains secondary to the user's pullback model.
5. **RESISTANCE / SHORT WATCH:** show only after a separately specified and independently validated short/rejection strategy exists. Resistance proximity alone must not create a short recommendation.
6. **AVOID / REJECTED:** failed trend, stale/missing data, poor liquidity, event/gap risk, insufficient room, invalid structure, or unacceptable R:R; always show the reason.

Each retained row should answer without opening another page:

- stock and live/last price;
- action bucket and recommended timeframe;
- HTF trend/location and relevant support/resistance zone;
- trigger still required or exact confirmed entry zone;
- invalidation, SL, T1/T2 and R:R when permitted;
- distance to entry/support/resistance;
- scanner provenance and JOVADO evidence summary;
- data-through/source/freshness, event-risk warning, expiry and next check time;
- quick actions: open Research, pin, snooze, dismiss with reason, acknowledge entry, and journal.

### Transparent priority ordering

Priority should be lexicographic/gated, not an opaque blended buy score:

1. valid/fresh canonical data;
2. approved strategy family and setup state;
3. confirmed HTF trend plus location at a valid level;
4. trigger state (`CONFIRMED` before `ARMED` before merely approaching);
5. acceptable liquidity/slippage/event risk;
6. room to resistance and approved minimum R:R;
7. scanner diversity after correlated-family de-duplication;
8. recency and distance to the actionable zone.

The UI may display these factors and filters, but it should not claim that more scanner hits automatically means a better trade.

### Daily operating cycle

| Period | System responsibility | Trader-facing result |
|---|---|---|
| Pre-market | Sync/validate completed data, run approved scanners, merge candidates, compute confirmed anchors, apply event/risk gates. | Morning plan with READY, ARMED, WAIT, and AVOID buckets plus provider/job health. |
| Market open | Refresh quotes/developing candles; observe only retained candidates for zone touches, sweeps, reclaims, invalidations, and trigger proximity. | Live state and next required action; no per-tick recommendation noise. |
| 15m/1H closes | Re-evaluate the approved lower-timeframe trigger against unchanged/updated HTF context. | Promote/demote setup state and issue idempotent Telegram events. |
| Daily close | Promote the completed Daily anchor, recalculate levels/setups, apply the user's Daily-close trailing rule, and expire invalid entries. | End-of-day updates, trade management and tomorrow carry-forward list. |
| Weekly/monthly close | Promote the completed Weekly/Monthly anchor on the final exchange session and rebuild affected context. | Structural changes and higher-timeframe watchlist revisions. |

### Morning home / command-center layout

```text
┌───────────────────────────────────────────────────────────────────────────┐
│ JOVADO DAILY DESK  Market status · Data through · Upstox/jobs health     │
├───────────────────────────────────────────────────────────────────────────┤
│ TODAY: Ready 3 │ Armed 7 │ Wait at Support 18 │ Rejected 42 │ Alerts …  │
├───────────────────────────────────────────────────────────────────────────┤
│ [READY] [ARMED] [WAIT/PULLBACK] [RETEST] [AVOID]   filters/search       │
│ SYMBOL │ NOW/LEVEL │ TF │ ENTRY/TRIGGER │ SL │ T1/T2 │ NEXT ACTION      │
│ ...                                                                       │
├───────────────────────────────────────────────────────────────────────────┤
│ Changes since yesterday │ Active trades/trailing │ Upcoming event risk  │
├───────────────────────────────────────────────────────────────────────────┤
│ Scanner provenance / By Scanner (secondary audit view)                    │
└───────────────────────────────────────────────────────────────────────────┘
```

Opening a row deep-links to the same canonical Research report and setup ID; it must not run a different calculation or show a competing verdict.

### Scanner correctness and failure rules

- A scanner with zero hits for today's session is genuinely empty; old hits must not bleed into today because that scanner's own table has an older maximum date.
- Each daily aggregation uses one market-session anchor and records which scanners completed, failed, were disabled, or produced zero matches.
- A partial scanner run is labelled partial and cannot silently look like the complete morning universe.
- Stale imported results may remain visible for audit but cannot enter READY/ARMED buckets.
- Delisted/renamed/duplicate symbols are resolved by canonical instrument identity, not display text alone.
- A data/provider failure degrades or blocks the affected candidate with a reason; it does not substitute old values as live.
- User dismiss/snooze/manual notes are user-owned state and survive regenerated scanner results.

### Self-sufficiency boundary

The intended outcome is that the trader does not need to manually visit other chart/scanner websites or depend on another person to assemble the daily plan. JOVADO should own the normalized history, scanner orchestration, analysis, action board, monitoring, alerts, journal handoff, and audit trail.

It cannot be literally independent of internet/exchange data providers: live prices and candles still require Upstox or another licensed feed, and the Upstox OAuth token may require renewal. Therefore the home page must expose provider/token/database/job health, last successful sync, and a clear cached-after-market mode. A secondary data-provider strategy, automated backups, restore drills, exchange calendar, and observability are required before calling the system operationally self-sufficient.

### Additional safeguards recommended before daily reliance

1. A morning readiness gate that blocks live labels until required data/scanners are complete and fresh.
2. Exchange holiday/special-session and corporate-action adjustment handling.
3. Results/earnings and major corporate-event risk calendar.
4. Minimum price/turnover/spread/slippage filters and position-size rules.
5. Per-scanner and end-to-end false-positive, expectancy, and walk-forward tracking without curve-fitting.
6. Provider/worker/database monitoring, retry queues, backup/restore, and a visible last-known-good timestamp.
7. Journal feedback that records whether the alert was taken, skipped, won/lost, and why—used for evaluation, not for silently changing production rules.
8. Versioned configuration approvals so a threshold change creates a new ruleset and does not rewrite historical explanations.

## 18. Product decisions

### Approved — analysis ownership

Only raw data, provider/storage plumbing, and neutral presentation may be reused from Quantora. All derived analysis, verdicts, signals, scores, setups, and trade levels will be newly owned by JOVADO.

### Approved — method research and validation

Before implementing each new calculation, use the source hierarchy, method-note template, test ladder, and shadow/versioning rules in [`METHOD_RESEARCH_PROTOCOL.md`](METHOD_RESEARCH_PROTOCOL.md). Exchange/provider facts must come from primary documentation; indicator definitions should use the original/authoritative method; non-standard price-action concepts require explicit JOVADO rules and independent validation rather than an unsupported claim that one formula is universal.

### Decision 1 — canonical workflow

**Recommended:** Make `/research/[symbol]` the main Research page and embed the current Chart Intelligence experience inside it. Keep old URLs as redirects.

Alternative: keep Stock Profile and Chart Intelligence as separate top-level pages, accepting duplicate search and context switching.

### Decision 2 — first new JOVADO strategy scope

**Recommended:** Build and validate the user's primary style first: long-side pullbacks in an established higher-timeframe uptrend, at valid Monthly/Weekly/Daily support, with 1H liquidity-sweep/candle confirmation, low defined risk, and sufficient room to the next resistance. Add breakout and counter-trend models only after this model is stable.

Alternative: design all strategy families together, which increases ambiguity and makes validation slower.

### Decision 3 — provider and freshness policy

**Recommended:** During market hours use Upstox live quote plus confirmed closed candles; otherwise use the latest confirmed/cached data. Every section shows source and data-through time. Missing mandatory confirmation forces `WAIT`; non-critical external sections may degrade independently.

Alternative: fail the whole page whenever any provider is unavailable, which is simpler but less useful and less resilient.

### Decision 4 — Telegram lifecycle policy

**Recommended:** Build setup events and lifecycle persistence alongside the new analysis contracts, but enable Telegram transport only after the pullback strategy is validated. Start with watchlist/shortlist alerts for `ARMED`, closed-candle `CONFIRMED`, invalidation/stop, targets, Daily-close trail updates, stale data, and close. Require manual acknowledgement before treating an alert as an entered trade, and do not place broker orders.

Alternative: send a message on every scan/tick and automatically assume entry, which creates duplicate noise, inaccurate trade tracking, and unsafe ambiguity.

### Decision 5 — daily scanner output

**Recommended:** Make the Daily Command Center the startup page. Show symbol-first `READY`, `ARMED`, `WAIT AT SUPPORT/PULLBACK`, `BREAKOUT RETEST WATCH`, and `AVOID` buckets; keep “By Scanner” as a secondary provenance/audit view. Re-run every unique candidate through the same JOVADO engine and never use raw scanner-hit count as a buy-confidence score.

Alternative: keep only separate scanner lists, requiring the trader to merge duplicates, compare timeframes, and decide which scanner answer is authoritative each morning.
