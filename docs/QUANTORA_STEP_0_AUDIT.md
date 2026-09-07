# Quantora Step 0 read-only audit

Status: complete historical pre-copy audit. At the time of this inspection no Quantora files were edited and no copy, database, dependency install, or repository creation occurred. The approved one-way copy and first JOVADO-only foundation work happened later; see [`MIGRATION_STATE.md`](MIGRATION_STATE.md). Quantora remains untouched.

Audited source:

- `/Users/jaimin/Downloads/quantora-main-2`
- 420 source/artifact files after excluding generated dependency/build directories
- no source `.git` directory
- no live `.env` file; only backend and frontend examples
- no source `docs/` architecture set; the only Markdown files are the frontend framework README and local agent instructions. Architectural behavior therefore had to be traced from code, migrations and detailed inline provenance comments.

Comparison baselines:

- this repository's `CHART_INTELLIGENCE_BLUEPRINT.md`
- this repository's migration, functional-inventory and design-system documents
- the existing JOVADO Next.js/FastAPI/PostgreSQL foundation
- the legacy Streamlit project remains an untouched parity oracle

## Executive decision

The Quantora archive is materially more complete than the current JOVADO foundation for Research, Scan, Indices, charting and multi-timeframe analysis. It should be used as a functional port source, not treated as the final JOVADO architecture.

The safe path is:

1. Preserve Quantora, the legacy Streamlit project and the current JOVADO foundation unchanged.
2. After explicit confirmation, create a fresh standalone working copy named **JOVADO** at `/Users/jaimin/Documents/Codex/2026-09-04/jovado`.
3. Use Quantora as the starting functional surface for Research, Scan, Indices and Trend Analyzer.
4. Port the current JOVADO foundation's operational API contracts, encrypted-secret handling, Watchlist/Alerts domains, complete navigation inventory and three-layer token system into that copy.
5. Refactor analysis behind deterministic backend contracts before declaring chart-intelligence parity; do not preserve unsafe or contradictory implementation details merely because they currently render.

The recommended destination was checked during this audit and did not exist. It is distinct from both `/Users/jaimin/Downloads/quantora-main-2` and `/Users/jaimin/Documents/Codex/2026-09-02/jovado`.

## Detected stack

### Frontend

- Next.js 16.3.0 App Router
- React and React DOM 19.2.8
- TypeScript 5
- Tailwind CSS 4
- Lightweight Charts 5.2.0
- TanStack React Table 9.1.2
- ESLint 9
- local-browser API base defaults to `http://localhost:8010`

The frontend is a single Next.js application under `frontend/`. It has no component library dependency and no generated API client.

### Backend

- FastAPI 0.115 or newer
- Uvicorn 0.32 or newer
- synchronous SQLAlchemy 2.x and psycopg 3
- Alembic 1.14 or newer
- Pydantic Settings
- synchronous HTTPX calls
- Upstox Python SDK
- pandas, NumPy and yfinance
- pytest, with only two focused test modules (`test_rsi.py` and `test_footprint.py`)

The backend is a single FastAPI application under `backend/app`. Routers call synchronous engines and repositories directly. There is no queue/worker package, application authentication layer, API version prefix or common response envelope.

### Infrastructure

- Docker Compose provisions PostgreSQL 16 Alpine only.
- PostgreSQL is mapped to host port 5433 and uses a named Quantora volume.
- Quantora has no frontend or backend Dockerfile.
- No CI configuration, deployment manifest, scheduler manifest or process supervisor is present.
- The current JOVADO foundation already has separate web/API Dockerfiles, PostgreSQL 17, a root Compose stack and workspace scripts.

## Configuration and secret boundary

Committed configuration artifacts:

- `backend/.env.example`: `DATABASE_URL`
- `frontend/.env.example`: `NEXT_PUBLIC_API_BASE_URL`
- `backend/app/core/config.py`: database URL plus Upstox API key, API secret and redirect URI settings
- root `docker-compose.yml`: committed development database defaults

No live secret file was found and no secret value was printed during this audit.

Gaps that must be fixed before the copy is run as JOVADO:

- The backend example omits the three Upstox settings actually required by the code.
- Upstox access and extended tokens are stored as plaintext in `india.upstox_tokens`; JOVADO already has an encrypted-secret pattern and must use it.
- The OAuth login route does not generate/validate `state`, so the callback lacks the expected CSRF binding.
- The callback renders provider-returned identity fields into HTML and should escape or avoid interpolating them.
- `/health` returns the raw database exception string.
- CORS is hard-coded to one development origin.
- There is no application authentication or user isolation. Quantora comments explicitly assume a single user for chart drawings.

## Database and migrations

Quantora uses SQLAlchemy declarative models, synchronous sessions, PostgreSQL schemas and Alembic. The archive contains 38 linear migrations with one detected head: `dacfaa56efb0` (`add_chart_drawings`). The root migration creates `india`, `usa` and `crypto`; current models are implemented only in `india`.

The code defines 43 tables. The main groups are:

- Market/reference: `prices`, `bt_prices`, `monthly_returns`, `nse_symbols`, `sectors`, `indices`, `index_constituents`, `index_value_history`
- Derivatives/participation: `fo_oi`, `fo_candles`, `fii_dii`
- Intraday/provider: `intraday_candles`, `upstox_tokens`, `upstox_backfill_jobs`
- Analysis/cache: `verdict_cache`, `symbol_heat`, `scan_hub_symbol_context`
- Footprint: `footprint_candles`, `footprint_levels`
- User chart state: `chart_drawings`
- Scanner outputs: 23 dedicated alert/result tables covering Pattern, Staircase, Inside Bar, Daily Breakout, 20 EMA, IPO, Shoot Demand, Cup Pattern, Big Movers, 21-day Consolidation, weekly/daily VCP, Chartink 20 EMA, 3-week Tight Close, PPC, Bullish Swing, RVB Breakout, 3-week Tight Base, Setup, Shortlist, CSS, Industry Strong and S/R S-Wave.

Important semantics:

- `prices` is the current daily OHLCV/delivery dataset keyed by `(symbol, date)`.
- `bt_prices` is distinct yfinance-derived backtest history, also keyed by `(symbol, date)`.
- The audit therefore resolves the blueprint's speculative legacy `equity` versus `prices` question: Quantora's actual current daily table is **`india.prices`**; there is no `equity` model.
- `intraday_candles` is keyed by `(symbol, timeframe, ts)`, includes source/fetch time, and currently represents `1minute` and `60minute` data.
- `fo_candles` is a separate F&O-only intraday store rather than the canonical intraday series.
- `nse_symbols` uses the exchange symbol as identity and stores an optional Upstox instrument key. It has no durable internal instrument ID, ISIN or alias history.
- `verdict_cache` overwrites a symbol/day result and stores a denormalized summary plus JSONB. It has an engine version but no immutable run ID, input fingerprint, rule/config versions, evidence identities or complete lineage.
- Footprint records already model engine/config versions and `complete`, `partial` or `insufficient_data`; this is a useful pattern to adapt.
- Daily/backtest/F&O tables do not consistently carry provider, retrieval time, adjustment mode, completeness, revision or quality metadata.
- No actual PostgreSQL instance or row contents were inspected, so source migrations and models—not runtime row counts—are the evidence for this report.

The migration chain should not be merged mechanically with the current JOVADO Alembic history. Create a reviewed JOVADO baseline or a deliberately reconciled bridge migration, then prove a clean upgrade on an empty database and a sanitized imported snapshot.

## Providers and data flows

### Legacy SQLite to PostgreSQL

The primary daily workflow still depends on the legacy SQLite database:

- `scripts/migrate_sqlite_to_postgres.py` opens a supplied SQLite database read-only for one-time `TRUNCATE`/copy/validation workflows.
- `scripts/sync_sqlite_daily.py` performs incremental watermark-based synchronization.
- The default SQLite path is a user-specific absolute path outside the archive.
- The daily pipeline points to a second stale, user-specific absolute Quantora path.
- The pipeline comments refer to a launchd plist, but that plist is absent.

This means the archive alone cannot reproduce current daily data. JOVADO still needs a safe copy of the actual SQLite database and any external scanner artifacts, with checksums and count/date reconciliation.

### Upstox

Upstox supplies:

- OAuth authorization/token exchange
- V3 historical and intraday candles
- V2 live quotes
- the NSE instrument-master gzip
- index instrument mappings

The access token is documented as requiring daily browser reauthentication. Historical backfill has useful checkpoint, chunking, rate-limit retry and resume behavior, but it defaults to a ten-symbol pilot and only writes one-minute and 60-minute series. It is a command-line job, not a general observable queue.

The symbol-to-provider mapping is string-symbol based and does not actually perform the ISIN verification implied by comments. This must be upgraded before provider precedence can be trusted across renames or similarly named instruments.

### yfinance

yfinance is used for market regime, Nifty relative strength, sector/index fallback and history, fundamentals, dividends/splits and sector heatmap data. Several consumers use short in-memory TTL caches. Provider results generally lack durable source/as-of/error lineage.

### NSE and Google News

- NSE's public HTTP endpoints supply corporate announcements.
- Google News RSS supplies company/industry news.

Both flows are request-time integrations. They need provider-policy review, rate limits, cached freshness and explicit unavailable states before production use.

### Derived/local datasets

- F&O snapshots and participation data read PostgreSQL tables originally populated from the legacy database.
- Scanner endpoints read precomputed scanner result tables.
- Footprint jobs derive daily/weekly footprint data from stored intraday candles.
- Index values prefer Upstox when mapped and fall back to yfinance/history.

No licensed-provider registry, provider health telemetry, precedence manifest or end-to-end freshness policy was found.

## Timeframe and closed-candle behavior

The Trend Analyzer and Quick Look use exactly `15m`, `1h`, `1d`, `1w` and `1m`.

- `15m`: fetched from Upstox intraday/historical data for roughly 45 days.
- `1h`: fetched from Upstox historical data for roughly two years.
- `1d`: stocks use `india.prices`; indices use Upstox with fallback paths.
- `1w` and `1m`: derived by resampling daily data.

Strengths include ascending normalization, timeframe-specific history and extensive closed-structure reasoning in the analyzer. Remaining contract gaps are material:

- each timeframe can be fetched independently during one analysis, so there is no guaranteed shared as-of snapshot;
- the calculation function owns retrieval rather than accepting a frozen normalized bundle;
- the canonical output does not record latest closed candle, source ranges, adjustment mode or input fingerprint;
- no uniform `is_complete` field protects against partial-period or incomplete intraday bars;
- weekly/monthly delivery resampling converts missing delivered volume to zero, which can turn missingness into a depressed percentage;
- stock profile charts and Quick Look use different intraday paths (`fo_candles` versus live Upstox), so their coverage and values can diverge.

## API and feature surface

The backend exposes 61 route functions.

Operational/data routes:

- `GET /health`
- `GET /api/upstox/login`
- `GET /api/upstox/callback`
- `GET /api/upstox/status`
- daily and weekly footprint reads
- chart drawing create/read/update/delete

Research routes include:

- symbol search
- stock overview, chart and Quick Look chart
- stock Trend Analyzer and Smart verdict
- delivery/volume, OBV, breakout/retracement and candle snapshots
- seasonality detail
- F&O snapshot, OI/price history, PCR history, buildup history and strike OI change
- corporate dividends/splits, peers, announcements and industry news
- index list, constituents, overview, Quick Look chart and Trend Analyzer
- sector performance
- seasonality
- 23 scanner feeds plus the scan-hub aggregate

Frontend routes:

- `/` redirects to `/research/stock-profile/RELIANCE`
- `/research/stock-profile/[symbol]`
- `/indices`
- `/scan`
- `/trend-analyzer`

The top navigation enables Research, Scan, Indices and Trend. Track and F&O remain disabled placeholders. The stock profile has Overview, Delivery, Seasonality, F&O Data and Corporate Action tabs. It includes interactive Lightweight Charts, indicators, persistent trendline/horizontal/rectangle/Fibonacci drawings and a multi-panel technical view. A continuous index ticker and light/dark CSS variables already exist.

Quantora does not contain the complete legacy surface: Watchlist, Journal, Alerts, most Track workflows, full F&O workspace/live daemon, AI Tech areas and numerous legacy scanner/backtest workflows remain absent. The current JOVADO foundation has working Watchlist and Alerts slices and a complete honest navigation inventory; those should not be lost.

## Analysis-engine findings

### Trend Analyzer

`backend/app/engines/research/trend_analyzer.py` is the strongest port candidate. It already implements:

- independent 15m/1h/1d/1w/1m analysis;
- ATR-adaptive multi-window support/resistance clusters;
- touch, rejection, breakout and reaction classification;
- limited cross-timeframe level confluence flags;
- HH/HL/LH/LL structure, BOS and CHOCH;
- structure-anchored order blocks and three-candle imbalance;
- premium/discount, liquidity sweeps and price-location synthesis;
- consolidation, relative volume, Wilder ADX, RSI room and ATR-normalized velocity;
- per-timeframe summaries and Monthly/Weekly/Daily/1H/15m top-down synthesis;
- confidence/provenance tags such as `proven`, `extrapolated` and `new`.

It is deliberately explicit and does not use a composite score, which aligns well with the blueprint.

It is not yet the canonical JOVADO engine:

- it fetches provider/database data inside analysis instead of accepting frozen canonical inputs;
- thresholds are module constants rather than a versioned manifest;
- it has no run/input/config fingerprint or stable evidence IDs;
- it does not persist immutable reports;
- S/R confluence is a lower-timeframe boolean against one strongest higher-timeframe zone, not a canonical cluster with all source members;
- order blocks retain recent confirmed origins, but do not expose the blueprint's auditable `FRESH`, `RETESTED`, `INVALIDATED` lifecycle for each block;
- reaction categories are valuable, but there is no named contextual candlestick-pattern layer;
- there is no canonical action/entry/invalidation/target/R-risk trade map;
- the 2,186-line analyzer has no dedicated tests in the archive.

### Smart Engine

Quantora already ports substantial Smart Analysis code under `backend/app/engines/smart_engine/`, including analyzers, signal engine, trade setup, full analysis and daily cache. Its version string is `2.0.0-quantora-1`.

Important parity exceptions and defects must be frozen in fixtures rather than silently accepted:

- RSI was intentionally changed to true Wilder RSI.
- Structure scoring uses a 20-point cap instead of the earlier legacy 15-point contract.
- F&O analysis is partial: OI buildup/correlation exist; PCR, max pain, IV, walls, rollover and FII/DII paths return unavailable/default states.
- Smart Analyzer ADX uses an EWM approximation while Trend Analyzer uses true Wilder ADX, creating two definitions for the same named indicator.
- If Nifty data is missing, relative-strength logic substitutes zero benchmark return and can emit `STRONG` or `LAGGARD` instead of `UNKNOWN`.
- Several analyzers import the global database engine or call yfinance directly, despite a nominal pure-function boundary.
- broad exception handling often converts provider errors to silent unknown/default values without structured lineage.
- the cache mutates the symbol/day record instead of preserving immutable analyses.

### Frontend Decision Box

`frontend/src/lib/decisionBox.ts` must not be reused as calculation logic. It computes direction, entry, stop, target and R:R in the browser. On a neutral/HOLD verdict it chooses LONG or SHORT based on the price's side of a midpoint, and it always creates an opposite-direction alternative with a fixed one-percent stop.

This conflicts directly with the blueprint's backend-only deterministic report, unavailable-data discipline, explicit trade priority and initial long-only interpretation. The visual component may be retained after it becomes a pure renderer of backend-issued trade-map data.

## Component disposition matrix

| Quantora component | Disposition | Evidence/location | Decision |
|---|---|---|---|
| Next.js Research/Scan/Indices/Trend pages | `REUSE` | `frontend/src/app` and `frontend/src/components` | Preserve functional UI and workflows, then rebrand and attach JOVADO contracts. |
| Lightweight Charts wrappers and drawing tools | `REUSE` | chart components plus `chart_drawings` API/model | Good parity value; add JOVADO identity/auth boundary and typed API errors. |
| CSS theme variables and continuous ticker | `ADAPT` | `frontend/src/app/globals.css`, navigation/ticker components | Map into JOVADO's primitive → semantic → component token system; preserve ticker behavior. |
| Trend Analyzer computations | `PORT` | `backend/app/engines/research/trend_analyzer.py` | Retain algorithms and provenance comments behind frozen-input/domain contracts; add tests, manifests, evidence and persistence. |
| Trend Analyzer frontend | `REUSE` | `/trend-analyzer`, grid/types/banner | Strong explanation surface; render canonical report fields and honest unavailable states. |
| Smart Engine | `PORT` | `backend/app/engines/smart_engine` | Required for parity, but isolate data access and freeze known legacy/Quantora differences. |
| Browser Decision Box calculations | `REPLACE` | `frontend/src/lib/decisionBox.ts` | Backend trade-map engine must be authoritative; UI becomes presentation only. |
| Quick Look provider orchestration | `ADAPT` | `backend/app/engines/research/quicklook_chart.py` | Keep timeframe UX and chunk logic; move retrieval/normalization/freshness to provider-neutral services. |
| Upstox adapters and backfill chunking | `ADAPT` | `backend/app/engines/data/upstox`, `.../jobs/upstox_backfill.py` | Reuse protocol knowledge, retries and checkpoints; replace token storage, symbol identity and observability. |
| SQLite migration/sync scripts | `ADAPT` | `scripts/migrate_sqlite_to_postgres.py`, `scripts/sync_sqlite_daily.py` | Preserve read-only import semantics; remove absolute paths and add reconciliation/lineage. |
| Quantora Alembic/models | `ADAPT` | `backend/alembic`, `backend/app/db/models` | Treat as schema evidence; reconcile with JOVADO migrations instead of joining heads blindly. |
| Scanner engines/tables/routes | `PORT` | scanner engines, 23 result models/routes, scan hub | Preserve filters/order/outputs with golden fixtures; run computations as jobs. |
| Footprint engine/schema | `PORT` | `backend/app/engines/footprint`, footprint models | Version/config/completeness shape is valuable; expand tests and canonical lineage. |
| Request-time yfinance/NSE/RSS calls | `ADAPT` | research engines | Keep capability, add provider policy, caching, freshness, rate limiting and failure evidence. |
| Plaintext Upstox-token table | `REPLACE` | `backend/app/db/models/upstox_token.py` | Use encrypted secret storage; never expose tokens in report/log evidence. |
| Hard-coded paths and external launchd assumption | `REPLACE` | daily pipeline and sync script | Use configured paths plus an application job/worker boundary. |
| Quantora health/CORS/error surface | `REPLACE` | `backend/app/main.py` | Adopt JOVADO `/api/v1/health`, `/ready`, capabilities, settings and safe error contracts. |
| Watchlist, Alerts, full navigation and token hierarchy | `REUSE` from current JOVADO | current `apps/api`, `apps/web`, `docs` | These are more complete/safer than Quantora and must be brought into the new working copy. |
| AI narrative/agent | `DEFER` | not implemented | Consume a frozen deterministic report only after parity; never alter trading facts. |

## Implementation-ready gaps

### Gate 0 — before running the copied project

1. Create the destination only after confirmation and verify it is still absent.
2. Copy source without build caches, environments, Git metadata, databases, logs or secrets.
3. Rename Compose project/container/volume/database identities and confirm ports before starting anything, preventing collision with Quantora or the current JOVADO stack.
4. Create fresh environment files from a merged JOVADO contract; do not copy credentials.
5. Replace hard-coded absolute filesystem paths.

### Gate 1 — data contract

1. Obtain an approved read-only copy of the actual SQLite database and external scanner artifacts.
2. Produce table/row/date/null/duplicate profiles and reconcile import counts.
3. Approve a stable instrument identity and alias/ISIN/provider mapping strategy.
4. Approve canonical candle fields, decimal precision, source/as-of, adjustment mode, revision, completeness and quality semantics.
5. Define one source/precedence policy for D/1H/15m and deterministic weekly/monthly resampling.

### Gate 2 — deterministic engines

1. Capture sanitized golden fixtures before changing Smart/Trend algorithms.
2. Split fetching, normalization, features, rules, trade map and persistence into the blueprint's declared boundaries.
3. Resolve the RSI/ADX/structure-score and missing-benchmark discrepancies as explicit compatibility versions.
4. Add stable evidence IDs, rule/config/engine versions, warnings, provider lineage and input fingerprint.
5. Implement order-block lifecycle, contextual candle evidence, consolidation/breakout state and a backend-only trade map.
6. Persist immutable reports and prove single-symbol/bulk determinism.

### Gate 3 — platform parity

1. Add a resumable job/worker contract with status, progress, idempotency and cancellation for data sync, backfills, scans and footprint work.
2. Add encrypted Upstox credentials/tokens, OAuth state validation and provider health/status.
3. Import the current JOVADO Watchlist/Alerts domains and keep user-owned data separate from regenerable market data.
4. Restore every missing legacy Track, F&O, scanner/backtest, journal and AI Tech workflow before any removal or redesign.
5. Add contract, engine, migration, provider-failure, timezone/closed-candle and end-to-end workflow tests.

## Historical confirmation-gated, non-destructive copy plan

This section records the plan as reviewed before approval. It was subsequently executed with the exclusions and verification documented in [`MIGRATION_STATE.md`](MIGRATION_STATE.md).

Recommended project:

- product name: `JOVADO`
- destination: `/Users/jaimin/Documents/Codex/2026-09-04/jovado`
- source: `/Users/jaimin/Downloads/quantora-main-2`

Proposed sequence after explicit approval:

1. Re-check that the exact destination does not exist; stop rather than merge if it does.
2. Generate and retain a source manifest with relative paths, sizes and SHA-256 hashes.
3. Perform an `rsync` dry run into the new directory, excluding `.git`, `.env`, `.env.*` except examples, `node_modules`, `.next`, `.venv`, `__pycache__`, pytest/lint/type caches, logs, databases and local PostgreSQL data.
4. Review the dry-run manifest; then perform the one-way copy. Do not write back to Quantora.
5. Record the source manifest and these anchor hashes in the destination audit record:
   - backend requirements: `351cc65d82f490a2c24eaf0e5e442caf3cb4ebc3dc26f895b62c7243f08df3c8`
   - frontend lockfile: `a3aa382cd8c48cb7c4d9f7e7dcd65356fa4c2bed36838cb5fd201249343edf09`
   - Compose file: `7f7cbb29280079c039ed61223b5d65905040485086cedf3f10b075602f753f57`
6. Before any service starts, rename Quantora package/app metadata, browser storage keys, API title, Compose database/container/volume names and conflicting ports to JOVADO-scoped values.
7. Merge JOVADO's environment contract and encrypted-secret approach without copying live values.
8. Install dependencies fresh in the destination; never copy build or virtual-environment directories.
9. Run static checks, unit tests, a clean migration against a disposable empty JOVADO database and read-only smoke tests.
10. Import JOVADO documentation/navigation/tokens and begin only the approved foundation reconciliation. Do not initialize or push a GitHub repository.

The copy operation is intentionally paused at this gate. Confirmation is required before creating the destination or copying any Quantora content.
