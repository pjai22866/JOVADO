# Phase 1 Chart Intelligence foundation

Status: implemented and locally verified on 2026-09-04. The credential-safe Upstox adapter and frozen snapshot assembler are fixture-verified, and a guarded read-only RELIANCE acquisition has passed for all five timeframes. No database, account endpoint, or broker order endpoint was contacted.

## Delivered outcome

JOVADO now has its first backend-authoritative Chart Intelligence vertical slice. It accepts an explicit frozen bundle of Monthly, Weekly, Daily, 1H, and 15m closed candles, validates the bundle, evaluates deterministic trend and confirmed-pivot structure, and returns an immutable evidence-first report. The same input and rule versions produce the same fingerprint, run ID, timestamps, evidence, lineage, and report.

This is a foundation, not a live trading feature. It cannot fetch data from the analysis endpoint and cannot emit a buy/sell direction, entry, stop, target, risk/reward, or position size.

## Provider boundary

Pinned policy: `india-provider-policy-v1`.

| Timeframe | Ordered sources | Intended use |
|---|---|---|
| 15m | Upstox primary → Quantora DB secondary → Yahoo fallback | Closed intraday trigger observations |
| 1H | Upstox primary → Quantora DB secondary → Yahoo fallback | Closed tactical/setup observations |
| D | Quantora DB primary → Upstox secondary → NSE enrichment → Yahoo fallback | Primary decision history |
| W | Quantora DB primary → Upstox secondary → NSE enrichment → Yahoo fallback | Higher-timeframe structure |
| M | Quantora DB primary → Upstox secondary → NSE enrichment → Yahoo fallback | Macro context |

`DataGateway` accepts provider adapters through a protocol and records every attempt. A missing adapter, provider error, timeframe/provider mismatch, insufficient closed bars, or explicit unavailable state becomes typed evidence. It never imports a provider SDK or reads credentials itself.

The configuration endpoint reports only `not_configured`, `configured_unverified`, or `code_available_unverified`. `live_analysis_enabled` and `provider_calls_performed` are both false. It does not turn the presence of configuration into a connectivity claim.

## Frozen contracts and invariants

- Strict Pydantic models reject unknown fields and are immutable after construction.
- Every analysis bundle declares exactly one series for M, W, D, 1H, and 15m.
- Intraday candles require timezone-aware timestamps; Daily and higher candles require a trading date.
- All candles require timezone-aware close times, positive prices, valid OHLC geometry, and non-negative volume/OI when present.
- Analysis series accept closed candles only, ordered oldest-to-newest with unique close times.
- A `ready` series requires provider identity, retrieval time, candles, and a latest close matching its final candle.
- No series may contain a candle closed after the analysis `as_of` time.
- Price values remain decimal at the contract and calculation boundaries.
- Adjustment mode, provider symbol, retrieval time, latest close, quality flags, and candle counts are retained in lineage.

## Deterministic rules in this slice

Engine: `jovado-chart-foundation-0.1.0`  
Rules: `trend-structure-foundation-v1`

Trend uses last-close position, short/long simple-average alignment, and short-average slope. The pinned windows are:

| Timeframe | Short | Long | Slope lag | Minimum closed bars |
|---|---:|---:|---:|---:|
| M | 6 | 12 | 3 | 15 |
| W | 13 | 26 | 4 | 30 |
| D | 20 | 50 | 5 | 55 |
| 1H | 20 | 50 | 5 | 55 |
| 15m | 20 | 50 | 5 | 55 |

Structure uses confirmed pivot highs and lows with two bars on each side. Two highs and two lows are required before the engine claims bullish, bearish, or mixed structure. Insufficient data remains explicit.

Every timeframe emits stable data-gate, trend, and structure evidence IDs. Daily is the primary gate: a failed Daily series makes the report unavailable; valid Daily with missing context is partial; all valid series make the foundation report complete. Even a complete report returns `WAIT` because entry/risk rules are not enabled.

## API and UI

- `GET /api/v1/chart-intelligence/config` returns the static policy/configuration snapshot without dependency calls.
- `POST /api/v1/chart-intelligence/analyze` accepts only a caller-supplied frozen bundle and runs pure deterministic analysis.
- `/chart-intelligence` is a responsive, accessible workspace route with NSE symbol staging, five timeframe cards, provider paths, pipeline explanation, and a deliberately unavailable report state.
- Symbol search reuses the existing catalogue route only after the user types. If the local API/database is unavailable, the control reports that state and still permits a syntactically valid symbol to be staged manually.
- Staging a symbol changes only the URL/workspace. It never starts analysis or contacts a candle provider.

## Design-system boundary

`frontend/src/styles/tokens.css` is the single three-layer source:

1. Primitive palette, spacing, type scale, radius, elevation, and motion values.
2. Semantic canvas, surface, text, border, brand, positive, negative, warning, info, focus, and layout roles for dark and light themes.
3. Shared navigation, panel, input, button, status, and skeleton component tokens.

The new route contains no raw color literals. Legacy-compatible aliases keep the copied screens working while later pages migrate to semantic tokens. Global focus, skip-link, transition, and reduced-motion behavior is centralized.

## Files introduced or changed for this milestone

Backend domain and API:

- `backend/app/domains/chart_intelligence/contracts.py`
- `backend/app/domains/chart_intelligence/providers.py`
- `backend/app/domains/chart_intelligence/rules.py`
- `backend/app/domains/chart_intelligence/engine.py`
- `backend/app/api/chart_intelligence.py`
- `backend/app/main.py`
- `backend/tests/test_chart_intelligence.py`

Frontend foundation:

- `frontend/src/styles/tokens.css`
- `frontend/src/app/globals.css`
- `frontend/src/app/layout.tsx`
- `frontend/src/components/layout/TopNav.tsx`
- `frontend/src/lib/api.ts`
- `frontend/src/types/chart-intelligence.ts`
- `frontend/src/app/chart-intelligence/page.tsx`
- `frontend/src/app/chart-intelligence/_components/SymbolWorkspaceSearch.tsx`
- `frontend/src/app/chart-intelligence/chart-intelligence.module.css`

Planning/provenance documents were copied from the completed read-only audits and updated only to reflect the executed milestone. The pre-edit source checksum manifest remains unchanged as the provenance baseline.

## Verification evidence

- Backend: 48 tests passed.
- Frontend: ESLint passed.
- Next.js route type generation and TypeScript checking passed.
- Next.js 16.3 production build passed with its webpack compiler and includes `/chart-intelligence`. Turbopack also passed earlier in the milestone, then later hit a host sandbox restriction while its CSS worker attempted to bind a local port; this was an environment failure, not a source/build diagnostic.
- Two deprecation warnings originate in FastAPI/Starlette test-client dependencies; no test failed.

The compiled production frontend and backend started successfully together. Browser verification covered live NSE search fallback, the connected Upstox status, RELIANCE analysis, five timeframe switching, candlestick rendering, criteria detail, partial Smart Engine labeling, and the canonical `WAIT` gate. Evidence screenshots are stored under `docs/evidence/`.

The tests cover timezone and closed-candle guards, required five-timeframe input, provider order, fallback-attempt evidence, deterministic repeatability, model immutability, the Daily hard gate, the no-provider-call configuration contract, Daily close normalization, and Weekly/Monthly resampling. They explicitly verify that Friday's Weekly close is available on Sunday, an active week remains excluded until Friday 15:30 IST, and a month ending on a weekend is confirmed after its final regular weekday close.

## Explicitly deferred

- Durable provider orchestration and persisted analysis reports.
- Full freshness thresholds, exchange-calendar resampling, and adjustment reconciliation.
- PostgreSQL report storage and immutable report retrieval.
- Golden parity fixtures covering the ported Trend Analyzer and Smart Engine across representative symbols.
- Supplemental NSE delivery, Nifty/sector relative strength, F&O context, seasonality, and position sizing.
- Bulk jobs, Watchlist/Alerts consumers, AI narrative, US, and Crypto.

## Next gate

Capture sanitized provider-comparison fixtures and approve completeness, freshness, adjustment, resampling, and symbol-identity semantics. Compare canonicalized candles across Quantora DB, Upstox, NSE, and Yahoo before exposing live orchestration or migrating actionable entry/risk rules.
