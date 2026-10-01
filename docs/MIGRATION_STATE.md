# JOVADO migration state

Status: standalone copy, identity preparation, read-only Upstox Chart Intelligence, provider-backed Research v2, and the shared Technical Analyzer are implemented and UI-verified. PostgreSQL migration and the remaining dashboard domains are still in progress.

## Current implementation milestone

The first approved vertical slice adds:

- strict immutable canonical candle, five-timeframe input, evidence, lineage, and report models;
- the pinned India provider order for M/W/D/1H/15m, with adapters kept outside analysis logic;
- a deterministic trend/confirmed-pivot structure foundation with a stable SHA-256 input fingerprint and UUID run identity;
- read-only configuration and explicit-frozen-input analysis endpoints that perform no provider fetch;
- a centralized primitive → semantic → component token system and an accessible Chart Intelligence workspace route;
- fixtures for closed-candle invariants, provider fallback, missing Daily data, determinism, and no-live-analysis configuration.

The current calculation layer ports the copied Trend Analyzer criteria and legacy Smart Engine, adds indicator/candlestick evidence, and emits a conservative canonical trade map. Entry, stop, target, and R:R are released only when a legacy setup passes, the top-down state is confirmed, and mandatory supplemental inputs are available. Otherwise it returns `WAIT` with reasons. See [`PHASE_1_CHART_INTELLIGENCE.md`](PHASE_1_CHART_INTELLIGENCE.md).

The follow-on Upstox slice adds a masked backend-only manual-token setting, an HTTP adapter for closed-candle normalization, Daily-derived Weekly/Monthly aggregation, a shared-as-of five-timeframe assembler, live NSE symbol lookup fallback, and `POST /api/v1/chart-intelligence/live`. Weekly confirmation uses the Friday 15:30 IST regular-session boundary, so a Friday close is available on the weekend and remains the confirmed reference during the next incomplete week. Monthly confirmation uses the final Monday-Friday regular-session boundary; incomplete periods stay excluded. The UI shows the exact confirmed-through date on every timeframe card and selected chart. Setup and remaining gates are documented in [`UPSTOX_CHART_INTELLIGENCE_SETUP.md`](UPSTOX_CHART_INTELLIGENCE_SETUP.md).

The next foundation increment adds the independent `jovado-levels-1.0.0` engine. It consumes closed candles only, clusters confirmed fractal swings using a weighted centroid, scores zones from 0–100, applies role-flip/held-break/excessive-test evidence, and separately selects strongest, nearest, and practical decision levels. The UI exposes ranked support/resistance lists, explicit invalidation and breakout-acceptance prices, readable chart overlays, and a responsive buy/reaction versus sell/supply map. Quantora's inherited level, structure and liquidity outputs remain visible for parity comparison, not as JOVADO's final authority. The audit and design record is in [`QUANTORA_LEVELS_AUDIT_AND_JOVADO_V1.md`](QUANTORA_LEVELS_AUDIT_AND_JOVADO_V1.md).

The chart workspace now places the selected chart immediately after the five-timeframe cards. Clicking Monthly, Weekly, Daily, 1 Hour or 15 Min selects that timeframe and scrolls directly to its chart; technical readings remain directly below, followed by auditable criteria. The chart renders client-derived EMA 20/50/200 overlays, an automatic 80-candle regression trend, a dedicated Wilder RSI 14 pane with JOVADO's 60 upper and 40 lower bands, a dedicated volume pane, shaded support/resistance decision boxes and exact price lines. Every automatic chart layer can be toggled independently from a compact single-line rail, with one-click Plain and All presets. Plain mode removes all automatic overlays and panes while retaining manual drawings. Persistent manual Trendline, Horizontal Line, Rectangle and Fibonacci Retracement tools share the chart-drawings API and PostgreSQL model; selected drawings can be dragged or deleted. Auto-fit, PNG screenshot and fullscreen controls are also available. A fixed overlay readout now shows the hovered candle's Date/Time, Open, High, Low, Close, Volume and Bull/Bear direction, reverting to the latest candle when the pointer leaves; the existing table disclosure remains the accessible OHLCV fallback. Chart-specific semantic tokens distinguish EMA 20 cyan, EMA 50 violet, EMA 200 amber, RSI magenta, Support emerald, Resistance coral and volume colors in both dark and light themes. Production browser QA confirmed card-to-chart navigation, individual toggles, both presets, theme-safe redraw, drawing persistence, multi-candle OHLCV hover updates and the full indicator rail fitting in one desktop row. The responsive rules retain the previously verified no-overflow 390px layout.

Support/resistance v2 is now active. `jovado-levels-2.0.0` adds a regime-aware map, separately selects the nearest tactical zone and next distinct monthly/weekly/external-daily major zone, reports active-test and accepted role-flip states, and ports the user's timeframe-specific multi-window extremes into a complete M/W/D/1H/15m ladder. Current-bar rolling extremes remain visible as `DEVELOPING` but cannot be promoted to major structure until later closed bars confirm them. The chart defaults to all timeframe layers, collapses overlapping cross-timeframe levels into labelled confluence lines, and offers Focus, All, Off plus individual timeframe switches. Monthly violet, weekly amber, daily cyan, hourly blue, intraday slate, support solid, resistance dashed and developing dotted semantics prevent the previous same-color ambiguity. Price-discovery and breakout ATR projections are explicitly labelled planning projections and never historical resistance. Exact live validation cases and limitations are recorded in [`JOVADO_LEVELS_V2.md`](JOVADO_LEVELS_V2.md).

The clean-room Research v2 calculation layer now includes independent Trend, RSI/Momentum, Velocity,
and Market Structure engines. `jovado-market-structure-1.0.0` calculates confirmed Internal and
Major/External swings separately from each Monthly, Weekly, Daily, 1H, and 15m candle series. It
records pivot origin and later confirmation separately; labels HH/HL/LH/LL/EH/EL; classifies each
layer as bullish, bearish, range, transition, or insufficient; and emits close-confirmed BOS/CHOCH,
protected levels, wick-only liquidity evidence, and non-decision-eligible live probes. It contains no
score or confidence blend. The inherited UI `jovado-levels-2.0.0` remains available for parity and
will not be silently changed. The final clean-room `jovado-support-resistance-3.2.0` engine now
consumes this approved structure contract. It builds each zone from confirmed swing-candle
wick-to-body geometry, clusters only same-side swings, preserves timeframe/source lineage, records
exact independent reaction episodes and confirmed role flips, links overlapping multi-timeframe
confluence, and selects nearest, strongest and HTF-major levels without scores.
See [`MARKET_STRUCTURE_V1.md`](MARKET_STRUCTURE_V1.md) and
[`SUPPORT_RESISTANCE_V3.md`](SUPPORT_RESISTANCE_V3.md).

`jovado-liquidity-1.0.0` now consumes confirmed structure and level evidence to model separate
buy-side/sell-side pools, equal-high/equal-low clusters, ATR-normalized penetrations, same/multi-candle
reclaims, accepted breaks, follow-through and failed reclaims. Every event retains exact dates and
level context; open candles remain preview-only and no hidden institutional order flow is claimed.
See [`LIQUIDITY_ENGINE_V1.md`](LIQUIDITY_ENGINE_V1.md).

`jovado-fvg-1.0.0` and `jovado-order-blocks-1.0.0` now add independent M/W/D/1H/15m imbalance and
origin-zone evidence. FVGs preserve raw versus displacement-qualified status and exact fill/inversion
lifecycles. Order Blocks require an existing close-confirmed BOS/CHOCH, retain full/body/midpoint and
distal boundaries, distinguish Internal retracement from External continuation, link only qualified
FVG and reclaimed-liquidity evidence, and prove effectiveness from later retest excursion without a
score. Developing candles remain preview-only. See
[`ORDER_BLOCK_FVG_ENGINE_V1.md`](ORDER_BLOCK_FVG_ENGINE_V1.md).

`jovado-candle-formations-1.0.0` and `jovado-candle-confirmation-1.0.0` now separate raw candle
recognition from contextual confirmation. The raw registry covers conventional single-, two-,
three- and multi-candle formations plus Mother Bar/inside-bar compression, NR4/NR7, Fakey and
compression releases on every canonical timeframe. Overlapping names remain auditable while one
deterministic primary label prevents duplicate UI verdicts. The first contextual composite is the
approved Strong Support Compression setup: a wide-range rejection mother at active M/W/D support,
strict 1H/15m inside bars and aligned confirmed regular bullish RSI divergence. It exposes early and
strong close activation, formation and structural invalidation, expiry, structure and linked
liquidity/Order Block/FVG evidence, but cannot authorize a trade. See
[`CANDLE_FORMATION_CONFIRMATION_V1.md`](CANDLE_FORMATION_CONFIRMATION_V1.md).

`jovado-delivery-volume-1.0.0` now adds clean-room participation context. It calculates current
volume against a prior-only 20-bar baseline on every canonical timeframe, five-versus-fifteen volume
trend, dry-up sequences, OBV, Accumulation/Distribution, CMF(21) and confirmed structure-linked flow
divergence. An explicit NSE Daily delivery contract validates candle/date/quantity lineage, keeps
missing delivery unavailable rather than zero-filled, and produces quantity-weighted rolling,
Weekly and Monthly delivery context. Latest price/volume/delivery relationships are described as
accumulation, distribution, absorption, turnover-without-delivery or neutral evidence without
claiming participant identity, using a score, or authorizing a trade. See
[`DELIVERY_VOLUME_ENGINE_V1.md`](DELIVERY_VOLUME_ENGINE_V1.md).

`jovado-seasonality-1.0.0` now adds a clean-room, provider-neutral calendar-month evidence engine
over explicit monthly-return history. It preserves the legacy raw close-to-close return semantics
without inheriting legacy verdicts, returns all 12 months with mean, median, dispersion, quartiles,
positive/negative frequencies, recent-history stability and Tukey outlier sensitivity, and keeps
partial IPO months plus the live forming month outside confirmed history. The developing Monthly
candle may appear only as a non-decision preview. No score, confidence or trade authorization is
produced. See [`SEASONALITY_ENGINE_V1.md`](SEASONALITY_ENGINE_V1.md).

jovado-volatility-risk-1.0.0 now adds clean-room volatility and scenario-risk evidence on every
canonical timeframe. It calculates Wilder ATR(14), ATR%, per-bar realized volatility, instrument-
relative ATR-percent regimes, confirmed range expansion, same-candle ATR-normalized gap history and
separate live developing-range previews. Explicit Long/Short scenarios receive a visible 0.25-ATR
buffer beyond structural invalidation, per-unit risk, ATR distance and factual reward-to-risk when
an objective is supplied. Short-history stocks degrade to HISTORY_LIMITED; targets, account
quantity, scores, confidence and trade authorization are never invented. See
VOLATILITY_RISK_ENGINE_V1.md.

jovado-corporate-events-1.0.0 now adds a clean-room official-event safety layer. It accepts only
allowlisted HTTPS NSE, BSE and SEBI filing domains, validates source/domain identity, uses the
verified exchange calendar for session-aware event proximity, and distinguishes empty official
coverage from unavailable data. Splits, bonuses, consolidations and mergers audit price-history,
level, ATR and seasonality comparability against declared adjustment modes; results, board
meetings, dividends, capital changes, identity/listing changes and other material disclosures
produce factual context without sentiment, severity scoring or a trade call. See
CORPORATE_EVENT_ENGINE_V1.md.

`jovado-research-orchestrator-1.4.0` now composes the clean-room engines into one deterministic,
versioned report over one canonical M/1W/1D/1H/15m snapshot. It validates dependency report IDs,
preserves confirmed/developing coverage and marks missing delivery, benchmark, market-regime, F&O,
seasonality and official-event inputs explicitly instead of fabricating values. The approved
`jovado-setup-htf-sweep-pullback-1.0.0` now consumes exact Trend, Levels, Liquidity, Volatility and
Multi-Timeframe Context report IDs. It implements the user's HTF-support → 1H sweep/reclaim → 15m
retest-first workflow, trigger-high fallback, 0.30-ATR no-chase rule, 0.25-ATR structural stop
buffer, two-1H-bar expiry and minimum 1:2 R:R as explicit hard gates with no score. Entry geometry
is released only in `ENTRY_READY`; automatic order authorization remains false. The provider-backed symbol request layer and shared
Research/Technical UI wiring are now connected. See
[`CANONICAL_RESEARCH_ORCHESTRATOR_V1.md`](CANONICAL_RESEARCH_ORCHESTRATOR_V1.md).

`jovado-multi-strategy-registry-1.0.0` now evaluates nine hard-gated setup families independently
across Daily swing, 1H short-swing and 15m intraday lanes. Daily consumes Monthly/Weekly context,
1H consumes Weekly/Daily context, and 15m consumes Daily/1H context. The registry keeps every
candidate visible, identifies the closest developing setup, releases Entry/SL/Target/R:R only for
`ENTRY_READY`, suppresses a preferred trade when ready directions conflict, and uses no score.
Opening-range and VWAP setups are explicitly intraday-only. The Technical Analyzer renders the full
three-lane audit and Stock Research renders a compact per-lane summary. See
[`MULTI_STRATEGY_REGISTRY_V1.md`](MULTI_STRATEGY_REGISTRY_V1.md).

The next approved slice adds Step 1 validation and Step 2 persistent monitoring. The monitor compares
successive multi-strategy reports, stores one current observation per symbol plus deduplicated state
transitions, and refreshes the Technical Analyzer every 60 seconds. Only a changed `ENTRY_READY`
state is marked alert-eligible; no Telegram delivery or order authorization is active yet. See
[`SETUP_VALIDATION_AND_MONITOR_V1.md`](SETUP_VALIDATION_AND_MONITOR_V1.md).

The provider-backed `POST /api/v1/research-v2/symbol-report` boundary now resolves one NSE symbol,
acquires raw Upstox closed-candle facts and runs only the clean-room Research v2 report. Weekly and
Monthly candles are rebuilt from confirmed Daily observations; the active period stays excluded
until the verified exchange calendar closes it, internal missing-session periods are excluded, and a
legitimate first partial listing period is flagged for IPO-safe degradation. Live quote/developing
candle state remains separate, while missing supplemental inputs remain explicit. See
[`PROVIDER_SYMBOL_REPORT_V1.md`](PROVIDER_SYMBOL_REPORT_V1.md).

## Provenance

- Source: `/Users/jaimin/Downloads/quantora-main-2`
- Destination: `/Users/jaimin/Documents/Codex/2026-09-04/jovado`
- Source Git metadata: absent
- Eligible files copied: 417
- Pre-edit integrity: every copied file matched its source SHA-256 exactly
- Final destination files: 420
- Intentional identity/safety changes: 22 source-derived files plus three new documentation/provenance files

Source anchor hashes:

- `backend/requirements.txt`: `351cc65d82f490a2c24eaf0e5e442caf3cb4ebc3dc26f895b62c7243f08df3c8`
- `frontend/package-lock.json`: `a3aa382cd8c48cb7c4d9f7e7dcd65356fa4c2bed36838cb5fd201249343edf09`
- `docker-compose.yml`: `7f7cbb29280079c039ed61223b5d65905040485086cedf3f10b075602f753f57`

The source was read only. The copy excluded `.git`, live `.env` variants, databases, logs, dependency trees, Next.js output, virtual environments, Python caches, test/lint/type caches and operating-system artifacts. Only the two empty/example environment templates were retained. The complete pre-edit source checksum set is retained in [`SOURCE_COPY_MANIFEST.sha256`](SOURCE_COPY_MANIFEST.sha256).

The final source checksum manifest was compared with the pre-copy manifest and remained identical. At the copy milestone, the 22 changed source-derived files were limited to root ignore/Compose configuration; backend env/config/API title/daily-pipeline path; frontend env/readme/package metadata/brand/storage/API defaults and explanatory token comments; and the five maintenance-script database identity defaults. `README.md`, this file and the checksum manifest were the only newly added files at that point. Subsequent JOVADO-only work is deliberately not folded into the pre-edit source manifest.

## Identity preparation performed

- Product title and visible navigation brand changed from Quantora to JOVADO.
- Frontend package name and browser theme storage/event keys are JOVADO-scoped.
- FastAPI title is `JOVADO API`.
- Development database/container/volume identity is JOVADO-scoped.
- Reserved non-conflicting local ports are web `3010`, API `8020` and PostgreSQL `5440`.
- Database URL defaults in configuration and maintenance scripts use the reserved JOVADO development identity.
- Environment examples include empty Upstox credential fields; no credential value is present.
- Root ignore rules explicitly cover secret env variants, databases, logs, build output and local environments.

## Intentionally unchanged

- Alembic revision IDs and the inherited `india`, `usa` and `crypto` schema history.
- `*-quantora-1` calculation-engine version strings and code comments that record algorithm provenance.
- Existing route shapes, analysis logic, scanner behavior and database models.
- Legacy SQLite source-path defaults and external-provider workflows, which remain blocked pending data-contract approval.
- The client-side Decision Box calculation, plaintext Upstox token model and other Step 0 findings. They are known migration gaps and were not executed or expanded during identity preparation.

Changing an inherited engine version or calculation now would destroy the ability to compare JOVADO with the supplied source. Those changes require sanitized fixtures and an explicit parity exception.

## Secret and generated-artifact result

No live `.env`, `.env.local`, private key/certificate, token/cache database, SQLite/PostgreSQL data file, log, or `.git` metadata was copied. Local `node_modules`, `.next`, `.venv`, and Python cache artifacts now exist only as generated verification outputs and remain ignored.

The included database password is a local development placeholder. Upstox API key/secret values are empty in the example file. Inherited source code contains field names such as `access_token` and `client_secret`, but no assigned credential was copied.

The current milestone passes all 350 backend tests, frontend ESLint, TypeScript checking, and the Next.js production build using its webpack compiler. The build includes `/chart-intelligence`, `/research/stock-profile/[symbol]`, and `/trend-analyzer`. One dependency deprecation warning from FastAPI/Starlette's test client remains; no JOVADO test failed. The local stack (Next.js on 3010, FastAPI on 8020 and PostgreSQL on 5440) runs successfully. Live browser verification covered the Upstox connection badge, provider-backed RELIANCE Research page, Research-to-Technical navigation, canonical multi-timeframe decision context, chart workspace, and Chart Intelligence live monitor. The earlier responsive check at 390×844 remains valid. Screenshots are stored under `docs/evidence/`.

The credentialed read-only provider checks passed for RELIANCE M/W/D/1H/15m. The first check exposed and fixed the truncated final NSE hourly candle close (15:15 open, 15:30 close). The five-timeframe run then produced a complete deterministic foundation report with a non-actionable `WAIT` result. Redacted validation evidence is in [`UPSTOX_VALIDATION_2026-09-04.md`](UPSTOX_VALIDATION_2026-09-04.md), and the market interpretation is in [`RELIANCE_ANALYSIS_2026-09-04.md`](RELIANCE_ANALYSIS_2026-09-04.md). No token, account value, database write, or order was recorded.

## Next approval gates

1. Reconcile the earlier JOVADO foundation's operational API contracts, encrypted secret storage, Watchlist/Alerts domains, navigation inventory and design-token hierarchy.
2. Reconcile the Quantora Alembic history with the JOVADO migration history on a disposable empty database.
3. Obtain a separately approved read-only copy of the real legacy SQLite data and build row/date/null/duplicate reconciliation reports.
4. Freeze Smart Engine, Trend Analyzer, scanner and chart fixtures before refactoring any calculation.
5. Implement provider-neutral candles, source/freshness/completeness semantics, jobs and immutable evidence reports.
6. Continue moving legacy UI calculations behind backend-owned, auditable APIs; Chart Intelligence now follows this boundary.

The user subsequently approved private GitHub backup. The project is now tracked in the private
`pjai22866/JOVADO` repository; the legacy source project remains independent and untouched.
