# JOVADO Research Phase 1 — data and wiring audit

Date: 2026-09-15
Scope: `/research/stock-profile/[symbol]`, the full technical route, and shared chart drawings.

## Phase 1 decision

The Research page now follows the approved Quantora information hierarchy without copying Quantora's inherited verdict as a JOVADO recommendation. Price facts and raw provider/database observations may be shown when their source is available. Directional decisions, entry, stop-loss, targets, and setup suitability stay explicitly pending until the clean-room JOVADO engines are connected through a reviewed orchestration contract.

## Research blocks

| Block | Current source | Phase 1 state | Important boundary |
|---|---|---|---|
| Symbol search | `india.nse_symbols`, with Upstox instrument-master fallback | Live and wired | Upstox fallback can provide a symbol without a full local company name. |
| Company identity | `india.nse_symbols.name`, `india.sectors` | Live and wired | Sector/industry can be absent while catalogues are incomplete. Industry is displayed once, beside identity. |
| OHLC / previous close | latest two rows in `india.prices` | Live and wired | It is the latest stored closed session, not automatically a live quote. The as-of date remains visible. |
| 52-week range | last 252 stored daily sessions in `india.prices` | Live and wired | With fewer than 252 sessions it is labelled `Since listing`, not falsely called 52-week history. |
| Market cap / P-E | existing fundamentals provider/cache | Wired when provider data exists | Null is displayed as unavailable; no estimate is fabricated. Provider freshness should be exposed before production. |
| Price chart | `india.prices` for 1D/1W/1M; `india.fo_candles` for 15m/1H | Live and wired | Intraday coverage is restricted to the symbols present in `india.fo_candles`. Unsupported timeframes are disabled. |
| Volume + Volume SMA 20 | chart OHLCV response | Live and wired | Volume is a separate pane. Delivery percentage is deliberately kept out of the price chart and remains in its dedicated tab. |
| RSI 14 / 40–60 bands | chart response | Live and wired | RSI is on by default, blue, with only upper 60 and lower 40 reference lines. It is evidence, not a trade recommendation. |
| EMA / VWAP / Bollinger | chart response | Live and user-toggleable | Browser-local visibility preferences are saved; they are not yet account-synced. |
| Delivery | stored delivery fields + existing delivery endpoints | Live and wired | Missing delivery data is shown as unavailable. Existing `shock`/institutional interpretation is inherited and must not become a final JOVADO decision without review. |
| Seasonality | stored price history + existing seasonality endpoints | Live and wired | Sample size and years must remain visible; seasonality alone is never an entry trigger. |
| F&O | `india.fo_oi` / F&O endpoints | Live for eligible symbols | Most cash-market symbols legitimately return unavailable. |
| Corporate actions | existing dividend/split, announcement, peer and news endpoints | Partly wired | External fetch failures return unavailable. Official-source policy and explicit source/as-of metadata remain required before news is treated as decision evidence. |
| Technical summary | provider-backed `POST /api/v1/research-v2/symbol-report` over the canonical report | Backend acquisition/orchestration complete; Research UI not yet wired | One symbol request acquires raw Upstox candles and locks the shared as-of, timeframe coverage, engine versions and dependency lineage. |
| Trade setup | no approved clean-room setup orchestrator yet | Locked / pending | No Buy/Sell, confidence score, entry, SL, target or R:R is copied from the legacy verdict. |
| Watchlist / Alert / Compare | no completed account-backed workflow in this page | Visible but disabled | Disabled controls prevent a no-op from appearing functional. |
| News | existing external endpoint exists | Not enabled in the Research shell | Requires official/authorized-source allowlist, freshness, deduplication and failure states. |

## Clean-room engine inventory available for later orchestration

The backend already exposes deterministic, typed POST endpoints for trend, RSI/momentum, velocity, market structure, support/resistance, liquidity, fair-value gaps, order blocks, candle formations, candle confirmation, delivery/volume, relative strength, market regime, F&O context, seasonality, volatility/risk, and corporate events under `/api/v1/research-v2`.

They are **available but unwired** to the Research page. Wiring them one by one directly into cards would recreate the inconsistency the canonical contract is meant to prevent. The canonical backend report now provides:

- one canonical as-of timestamp and market-session state;
- normalized M/1W/1D/1H/15m coverage and insufficiency reasons;
- engine version/provenance for every section;
- confirmed-versus-developing candle separation;
- a locked setup gate that cannot authorize a trade;
- explicit complete, partial, unavailable and not-provided reasons for every section.

See [`CANONICAL_RESEARCH_ORCHESTRATOR_V1.md`](CANONICAL_RESEARCH_ORCHESTRATOR_V1.md). A provider-backed
per-symbol request builder and UI connection are the next phase; the UI must consume this single
response rather than independently invoking the modules.

## Drawing persistence contract and migration

- Canonical key: normalized NSE symbol plus normalized timeframe.
- Supported aliases normalize to `15m`, `1h`, `1d`, `1w`, and `1m`.
- `chart_context` remains stored as creation-source metadata so old rows and old clients remain compatible. It is no longer a visibility filter.
- Daily/weekly/monthly anchor times are stored as business dates. Intraday anchors are stored as UTC seconds. Each chart surface adapts that canonical time into its own lightweight-charts encoding.
- Research, Quick Look/Trend, and Chart Intelligence therefore load the same drawing set for the same symbol and timeframe.
- Create is idempotent by drawing ID, so a visible Retry cannot create a duplicate after an uncertain response.
- Create/move/delete operations are serialized per drawing. Save, load, failure, and Retry states are visible; API failures are not silently swallowed.
- Migration `0f8b7f8a5b13` normalizes existing symbols/timeframes and changes the lookup index without deleting existing drawings.

## Known gaps that must remain visible

1. **No application user identity exists yet.** The current product is a single-user local app, so drawings are canonical for that installation. Before multi-user deployment, add authenticated ownership on the server and migrate rows to the signed-in owner. Do not accept an arbitrary client-supplied owner ID.
2. **Chart preferences are browser-local.** Indicator/timeframe choices survive refresh in the same browser, but are not synchronized across devices until account preferences exist.
3. **Live quote versus stored close must be distinguished.** The Research hero currently shows the latest stored close and its date. A live ticker should use the Upstox quote endpoint with status/freshness and must never overwrite a confirmed candle close.
4. **Supplemental provider wiring is incomplete.** The symbol route now acquires closed Upstox candle facts, but Delivery, benchmark, breadth/VIX, F&O, seasonality and official-event inputs still need their provider/database adapters.
5. **Official event/news source policy is not fully enforced in the UI.** Until source identity, timestamp and fetch status are shown, news stays outside the decision summary.

## Next recommended wiring phase

Connect the Technical panel to the single provider-backed canonical response, then attach the explicit supplemental provider/database inputs. Keep Trade Setup locked until the user's strategies and readiness contract are approved. Add account identity before cross-device drawing/preference sync, and keep live quote status separate from closed-candle analytics.
