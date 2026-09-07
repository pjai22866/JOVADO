# JOVADO migration plan

Current position: safe copy and identity isolation are complete. The first Phase 1 Chart Intelligence foundation slice is implemented without provider or database activation. This plan remains the parity roadmap; completed work is recorded in [`PHASE_1_CHART_INTELLIGENCE.md`](PHASE_1_CHART_INTELLIGENCE.md).

For the implementation contract covering M/W/D/1H/15m analysis, zones, order blocks, trade-map actions, risk, audit evidence and the Quantora integration checklist, use the [Chart Intelligence blueprint](CHART_INTELLIGENCE_BLUEPRINT.md) as the primary source.

## Decision

The confirmed path is an incremental strangler migration:

1. Next.js 16 App Router owns navigation, interaction, charts and presentation.
2. FastAPI owns all business workflows, validation, orchestration and provider access.
3. Existing Python analysis modules are first wrapped behind stable service interfaces, verified against legacy outputs, then selectively refactored or ported.
4. PostgreSQL becomes the primary web database. SQLite remains a read-only migration source and parity oracle until signed off.
5. Long scans, downloads and live-terminal loops run as jobs/workers, not inside web request handlers.

This keeps functional behavior testable while removing Streamlit session-state and UI coupling one slice at a time.

## Target boundaries

```text
Browser
  └─ Next.js web
       ├─ route/page state
       ├─ reusable tables, filters, charts and forms
       └─ typed API client
            └─ FastAPI
                 ├─ REST/SSE contracts
                 ├─ workflow services
                 ├─ legacy-compatible calculation adapters
                 ├─ provider adapters (Upstox, NSE, yfinance, Telegram, RSS)
                 ├─ job queue/worker boundary
                 └─ PostgreSQL repositories
```

Provider responses must be normalized once, tagged with source/as-of/staleness, and kept out of UI code. Calculation functions should remain deterministic and accept data frames/domain objects instead of opening databases or rendering Streamlit directly.

## Phases and exit gates

### Phase 0 — inventory and executable foundation (this phase)

- Freeze the current code-derived inventory and known discrepancies.
- Establish the web/API/database monorepo, environment contract, health/readiness endpoints and centralized theme tokens.
- Establish the complete navigation map with honest `inventory`, `planned`, or `placeholder` status; do not fake migrated features.
- Exit gate: clean builds/tests, API readiness can distinguish configured from connected database, and legacy files are untouched.

### Phase 1 — data and parity harness

- Establish the centralized design system and coherent Home/operational route workbenches before page-by-page feature migration. Future legacy placeholders remain reference-only.
- Migrate each operational surface same-to-same behind the established route contract; do not wait for whole-dashboard logic before exposing honest empty/loading/error states.
- Obtain a backup/copy of the user's real `nse.db`, `.env` key names, Upstox instrument metadata and scanner-generated files without exposing secrets.
- Generate an authoritative SQLite schema/data profile, including all runtime-created tables and row/date counts.
- Create PostgreSQL migrations with explicit types, indexes, uniqueness, timezone handling and numeric precision.
- Split regenerable market data from user-owned state. Import user-owned state first with checksums/count reconciliation; rebuild caches only when equivalent.
- Build golden fixtures from representative symbols, dates, indices and empty/error cases. Compare legacy Python output to API output numerically with tolerances.
- Exit gate: database reconciliation passes and a parity test suite covers calculation primitives before UI migration.

### Phase 2 — platform services

- Implement provider interfaces, caching, retry/rate-limit policy, source freshness and credentials status.
- Implement Upstox OAuth callback/token refresh backend flow and Telegram secret storage.
- Add a job system for downloads, bulk scans, GCD precompute, multi-TF scans, cascade scans and the F&O daemon. Preserve manual-trigger defaults.
- Add job progress/cancellation/status contracts and SSE or polling; never hold a normal request open for full-universe work.
- Exit gate: data update and long-running workflows are observable, restart-safe and idempotent.

### Phase 3 — vertical parity slices

Implement each slice end-to-end, with its API, data, UI, exports and golden comparisons. Recommended order minimizes hidden dependencies:

1. Shell, market/data status and stock search.
2. Watchlist, categories, settings, journal and alerts (protect non-regenerable user data early).
3. Stock Profile Overview/Charts/Delivery/Seasonality/Corporate.
4. All Index and Sector Heatmaps.
5. Seasonality scan and Backtest.
6. Swing, Weekly Breakout, Hourly MA, My Scanners and Top Picks.
7. Smart Analysis/Trade Setup and SMC.
8. F&O workspace, then F&O Live terminal/daemon and strike analyzer.
9. Stage Watchlist, GCD, GCD Scanner, Gann Backtest and Multi-TF Scanner.
10. AI Tech Bulk/Indicators/Settings.

Exit gate per slice: legacy and JOVADO agree on fixture outputs and user workflows; loading, empty, stale, provider-failure and export states are exercised. The legacy page stays available until the slice passes.

### Phase 4 — whole-product parity sign-off

- Run the complete workflow checklist against the same data snapshot.
- Reconcile row counts, filters, sort order, rounding, date boundaries, IST market-hours behavior, exports and Telegram side effects.
- Performance-test broad scans and live refresh behavior.
- Produce a signed exceptions list for intentional bug fixes only.
- Exit gate: the user accepts JOVADO as functionally equivalent. Only then may the legacy dashboard be retired or visual scope change.

### Phase 5 — visual redesign and expansion

- Apply the final premium dark trading-terminal system to every migrated surface using centralized tokens.
- Add the continuous ticker and any approved home layout changes.
- Add, remove or simplify features only with explicit approval.
- Plan US and Crypto as provider/universe extensions after India parity, not as conditionals scattered through the UI.

## Current foundation API surface

The inherited application retains its existing Quantora-derived routes. The new Chart Intelligence boundary adds only:

- `GET /api/v1/chart-intelligence/config` — configuration and provider policy only; no dependency call.
- `POST /api/v1/chart-intelligence/analyze` — analyzes a caller-supplied frozen five-timeframe bundle; no fetching.

Future endpoints should be grouped by domain: `/market`, `/symbols`, `/research`, `/scans`, `/watchlists`, `/journal`, `/alerts`, `/fno`, `/jobs`, and `/providers`. Live provider orchestration remains disabled until its data semantics and credentials boundary are approved. Mutation endpoints require idempotency and audit fields where actions can trigger provider calls or notifications.

## PostgreSQL migration rules

- Keep shared workflow/account tables in the default schema. Put market-owned datasets in explicit `india`, `usa` and `crypto` schemas as those markets are migrated; India is the only active market scope in the parity phases.
- Use `timestamptz` for event timestamps and explicit exchange-local `date` for trading dates.
- Use `numeric`, not binary floats, for money, prices, strikes and order quantities where exactness matters.
- Preserve composite keys from SQLite; add surrogate IDs only when they improve web identity without changing uniqueness.
- Put ingestion metadata (`source`, `as_of`, `ingested_at`, `job_id`) on regenerable datasets.
- Keep user secrets out of tables unless encrypted with a managed key; environment/secret-store configuration is the foundation default.
- Do not point the web app at the live SQLite file or allow dual writes.

## Parity verification matrix

Every migrated feature needs tests at four levels:

1. Calculation: same inputs, same classifications/numbers within declared rounding tolerance.
2. Repository/API: same records, ordering, filters, pagination and error semantics.
3. Workflow: same controls, defaults, exports, mutation effects and progress behavior.
4. Visual acceptance: information hierarchy and all states present; styling is not the parity oracle.

High-risk golden cases include corporate actions, missing delivery data, expired Upstox token, empty F&O chain, NSE throttling, non-trading days, low GCD sample counts, consolidation-gated empty results, long/short reversal paths and Telegram send failure.

## Decisions still required before Phase 1 can complete

- A safe copy of the actual SQLite database and any external scanner artifacts, because they are absent from the audited source.
- Deployment target and managed services (PostgreSQL, worker/queue, secret store).

Confirmed decisions: JOVADO is single-user/private initially; historical alerts, delivery logs and Telegram configuration are migration scope. Telegram secrets require an explicit encrypted import and are never printed by the migration tooling.

None of these decisions blocks the foundation scaffold; all materially affect the production schema and deployment plan.
