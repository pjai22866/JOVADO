# Chart indicator integration checkpoint

Updated: 5 November 2026 (Asia/Kolkata).

## Session foundation implemented

- One effective-dated NSE cash-equity policy distinguishes continuous trading, closing auction and unverified late-session records. It handles the 3 Aug and 7 Dec 2026 regimes separately; non-CAS names retain their own close.
- Membership evidence is date-specific: same-day observed Upstox BOD snapshots, coverage-checked dated F&O database rows, or validated dated NSE originals. Today's list is never copied backwards. Unknown membership has an explicit flag and conservative boundary.
- Upstox closed 15m/1H inputs and developing previews use the same policy. Non-continuous raw rows are preserved separately in the acquisition contract and excluded from indicator inputs.
- Reported Daily close waits for its finality boundary; W/M previews and current-period confirmation use the corresponding calendar. Daily benchmark alignment uses matching confirmed trading dates; intraday matching still requires exact bar timestamps.
- Both the canonical Research/Trend chart and the compatibility chart response carry session context. The compatibility countdown now consumes backend session bounds instead of a browser weekday/15:30 assumption.
- The main Trend chart labels regular-session candles and reports how many late-session records were separated. These chart levels remain JOVADO's existing analysis; they are not represented as a completed LuxAlgo integration.

## Verification

- Focused backend suite: 413 tests passed (session policy, chart acquisition, Research v2, F&O restrictions and official reference parsing); subsequent canonical projection additions also passed the 371-test chart/Research subset.
- Frontend production build and TypeScript passed.
- Closed actual-data checks, performed outside the live session: TCS final regular 15m bar closes 4 Nov at 15:15 IST; IRCON (non-CAS in the observed current BOD) retains the 15:30 close. TCS 1H also ends at 15:15; reported Daily ends at the separate 15:35 finality boundary.
- The updated canonical Trend preview visibly shows “Session ends 03:15 pm IST” and separate late-session record count on the TCS 15m chart. Counts describe the fetched historical range, not just one trading day.
- No claim of market-open quote verification: the preview's live quote currently reports TOKEN_INVALID, while closed historical candles are available.

## Activation and remaining stages

Activated in the everyday app after the user ran the launcher on 5 November 2026. The managed API on port 8021 returned the new session contract for TCS (15:15 continuous close, 15:35 daily finality) and IRCON (15:30 continuous close/finality) for the current observed date. The normal frontend on port 3010 visibly showed the TCS 15m regular-session note and 19 separated late-session records.

The daily runtime lacks exact-date membership evidence for 4 November, although the isolated preview had that dated archive. It correctly exposes `cas_membership_unknown_conservative_boundary` rather than reusing today's membership. Consequently IRCON's 4 November final 15:15-open bar is withheld in the daily runtime until that historical reference is available; the preview's verified 15:30 historical close must not be claimed for the daily runtime. This historical archive coverage remains pending. Live quotes still report TOKEN_INVALID and require the normal Upstox connection renewal before market-open verification.

Next: pin and execute the original LuxAlgo S/R source on this classified input, compare confirmation/event times, then expose one shared personal-preview result to the chart and detail panel. Full TradingView-feed parity is not established, and provider prices are not to be overwritten to manufacture a match. SMC/HTF modules and the entry/SL/target engine are later stages; scanner/Telegram wiring remains deferred.

Licensing: the preserved LuxAlgo sources are CC BY-NC-SA 4.0 and the investigated PineTS runtime has its own license. Personal experimentation is separate from commercial/public distribution; commercial clearance is not claimed.

## Source references and limitations

- SEBI 16 Jan 2026: https://www.sebi.gov.in/legal/circulars/jan-2026/introduction-of-closing-auction-session-cas-in-the-equity-cash-segment-and-certain-modifications-in-the-pre-open-auction-session_99122.html
- SEBI 15 Oct 2026: https://www.sebi.gov.in/legal/circulars/oct-2026/review-of-certain-aspects-of-the-closing-auction-session-market-timings-and-settlement-methodology-for-derivatives-contracts_105293.html
- The verified exchange calendar currently covers 2026; unverified special-session timing is withheld, not invented. Old provider-observed weekday dates retain the pre-CAS convention; historical special-session/calendar completeness is not asserted.
- Original diagnostic artifacts are outside Git at `/Users/jaimin/Documents/Codex/LuxAlgo-research-sources-2026-11-04/tcs-15m/`.


## Five-timeframe trader workspace: first audit and presentation correction

5 November 2026. User objective: one stock workspace showing Monthly/Weekly/Daily/1H/15m structure, support and resistance ranges, close-based conditions and the next observation, with the same references on the chart and in writing.

Implemented in source:
- Cards and the main unified chart now consume the server-selected nearest support/resistance IDs through one shared projection. The chart no longer independently ranks a potentially different zone. Invalid/broken/stale or absent selections are withheld instead of silently substituted.
- Overlapping support/resistance is explicitly marked as a conflict before any ready strategy. A lane conflict also takes precedence over its candidate.
- A selected strategy's LONG/SHORT direction and its own timeframe remain explicit; its readiness is distinguished from the primary stock plan. An unselected ready strategy is not promoted into the card.
- Support/resistance are labelled buy-watch/sell-watch zones. Close conditions retain the backend ATR-buffered acceptance/invalidation prices; no new price is invented. Missing values remain unavailable instead of becoming zero.
- Cards show each timeframe's confirmation time separately from the shared confirmed spot. Each card opens its matching timeframe chart.

Saved TCS 4 November observation: Daily support 2408.20–2449.00 overlaps resistance 2404.10–2457.40. The 15m zones also overlap (support 2432.10–2458.00; resistance 2432.00–2446.00). Those are now review conflicts, not unqualified entry-ready labels. The existing 1H registry reports a LONG candidate while the primary plan remains ARMED; both scopes are now stated. This audits presentation against the saved canonical result, not independent proof that the underlying levels or strategy are profitable or LuxAlgo-equivalent.

Validation: 15 focused frontend checks pass, including server-selection identity, missing/stale/broken values, overlapping zones, opposing candidates and short-direction preservation. Production build and TypeScript pass. Browser preview on port 3012 visibly verified all five cards, overlap warnings on Daily/15m and LONG direction on 1H. The 1H card button selected the 1H chart (330 confirmed candles); these frontend corrections were activated after the user ran the launcher. The normal app on port 3010 visibly showed all five updated cards, Daily/15m overlap warnings, the scoped 1H LONG message, and the 15m card button selected the 15m chart (456 confirmed candles). Activation verified on 5 November 2026. Existing session-foundation activation remains completed as recorded above.

Remaining sequence:
1. Independently replay/audit zone origins, lifecycle changes, acceptance buffers and strategy gates across additional stocks and all five timeframes. Resolve historical session membership coverage.
2. Pin source/version/settings for original LuxAlgo S/R and SMC, then compare confirmed event times on identical inputs. No tutorial-specific tuned preset has been implemented or validated.
3. Publish one audited observation/readout contract for the entire workspace; extend chart annotations and written scenario explanations together.
4. Validate entry/stop/target management and holding-specific context separately, then market-open observations after renewing the provider connection. No orders or Telegram actions are part of this step.


## Automatic level checks and multi-stock reference audit

5 November 2026: added an independent Decimal arithmetic/lineage audit to each newly generated canonical report. It checks source candle OHLC, origin/confirmation IDs and timing, wick/body-derived bounds, median center, Wilder ATR acceptance/invalidation buffers and selected-zone identity. The report carries input/settings fingerprints and explicitly labels external indicator parity NOT_VERIFIED. The five cards expose the check result; calculation failure withholds the timeframe's chart/card S/R zones. Older saved reports explicitly show checks pending. These checks do not validate all strategy decisions or all lifecycle logic.

Actual frozen sample: TCS, RELIANCE, HDFCBANK, IRCON, INFY, all five timeframes. 1,062 zones / 2,043 source-evidence references: zero checked-invariant errors. Remaining review flags include overlapping zones, unverified adjustment basis and older calendar gaps.

Official LuxAlgo Library v6 source executed separately in PineTS 0.13.1: 25 timeframe cases, 23,598 Support/Resistance plot values matched a separate pivot-window oracle; 16,494 earlier values matched prefix replays. This is local math/series causality verification, not TradingView-feed/source-revision parity or break/alert parity. No application dependency or LuxAlgo production wiring added. Evidence and frozen snapshots: `/Users/jaimin/Documents/Codex/LuxAlgo-research-sources-2026-11-04/multi-stock-level-audit-2026-11-05/VERIFICATION.md`.

The exact 4 November BOD original was already present under project data/equity-sessions. A managed-runtime archive lookup gap caused it to be missed. The resolver now also reads the dated archive beside the configured project environment file, preserving exact-date/hash checks and explicit-root isolation. This fixes that reference gap in the new source. After launcher activation, all three managed backend files (audit, orchestrator and archive resolver) matched the source hashes; the normal TCS 1H audit passed without the missing-session reference flag. Older calendar/adjustment coverage is not thereby fixed.

Validation: 377 backend tests, 10 focused frontend checks and production/TypeScript build pass. Activated after the user ran the launcher on 5 November 2026. The normal app on port 3010 visibly showed all five Level checks; TCS 1H expanded to Checks Passed with 45 zones / 80 source-evidence references, while M/W/D/15m retained the appropriate Review Required states. Source/runtime hashes matched. This completes deployment verification of the new checks, not external indicator/feed parity.


## Lifecycle replay correction — 5 November 2026

Deeper replay found issues outside the earlier arithmetic-only audit: raw-zone side could change role without crossing the ATR break buffer; merged geometry could be backdated to an earlier source; reaction strength could be assigned to an early departure using later observations. Corrected in S/R 3.3.0, with buffered break-history roles, latest-source zone birth, completed reaction-window timing, retest requirements on all flips and protection from live-probe reactivation. Audit 1.1.0 independently checks break sequences and reaction timing. Old audit versions show checks pending in the cards.

Frozen five-stock replay: 25 full timeframe cases / 1,062 zones plus 50 truncated-history cases, zero audit errors. 697 unchanged-zone prefix comparisons: 1,153 break records and 1,600 completed-reaction records, zero differences. This remains bounded local verification; external feed/indicator parity and trade-plan validation are not complete. Details: `docs/SUPPORT_RESISTANCE_LIFECYCLE.md`. 388 backend tests and 11 frontend checks pass. Isolated production build and TypeScript passed. Preview verified S/R 3.3.0 / audit 1.1.0, with zero errors on a fresh TCS report. The stuck agent-started build PID 10961 was subsequently stopped through Activity Monitor; the main-project production build passed and its build lock is gone. After launcher refresh, managed S/R/audit/version files matched source hashes. Normal app verification on port 3010 completed: TCS 1H and 15m Checks Passed, M/W/D Review Required; expanded 1H showed 45 zones / 80 references and the new buffered-break/retest timing scope. Lifecycle correction deployment is complete; external indicator/feed parity and subsequent SMC/trade-plan stages remain pending.


## SMC and entry/stop/target verification — 5 November 2026

Completed local frozen-input checks on five stocks and all five timeframes. Fixed structure replay being affected by swing display retention, FVG inversion timestamp/reset behavior, and premature OB reaction grades. Structure, FVG and OB engine versions are now 1.0.1. Released strategy candidates reject inconsistent directional geometry, risk and RR. Invalid structural geometry is blocked before release.

Checked 3,002 retained swings, 1,622 structure events, 1,529 FVGs, 1,207 OB records and 135 candidates (14 released price plans). Stated geometry/lineage invariants had zero errors. 1,929 structure event prefix comparisons matched; 162 older records outside overlapping retention were explicitly excluded. S/R lifecycle/lineage checks were rerun against the updated structure dependency: all 25 timeframe cases passed. These are bounded checks, not exhaustive strategy profitability or non-repainting certification.

Original official Library SMC source executed in isolated PineTS 0.13.1, with only eight diagnostic boolean plots appended and original settings retained: 25 cases, 486 structure events, 65,976 prefix values, zero local prefix differences. FVG is disabled by that source's default. Drawings and OB/FVG parity have not been certified. JOVADO uses different pivot, reversal, break-buffer and mitigation rules. None of the 25 complete structure event sets equals JOVADO's retained output; TCS 15m has 14 original-source events versus 62 JOVADO events, seven exact time/layer/direction/kind coincidences. Do not present this as LuxAlgo-equivalent wiring.

The former Historical setup outcome card now says Conditional stop / target check and explicitly states entry fill and costs are not verified. The backend rejects neutral/incorrect geometry, developing/mixed or unordered candles and timestamps availability at confirmation close. The live endpoint recomputes the latest plan and normally has zero later candles; it does not persist an earlier entry through refreshes. A persisted execution-aware replay with order type, gap fills, lower-timeframe ordering, slippage and fees remains separate work. No win rate or trade-performance claim is supported by these checks.

External boundary remains open: TradingView currently shows delayed NSE_DLY data, previous OHLC observations differ from Upstox, and the Basic account blocks a separate saved verification layout behind upgrade. The existing user layout was preserved; no purchase or workaround. Identical exported OHLCV, adjustment/session settings, original script revision and matching settings are necessary for a defensible external parity claim.

Detailed evidence and repeatable scripts: `/Users/jaimin/Documents/Codex/LuxAlgo-research-sources-2026-11-04/smc-plan-verification-2026-11-05/VERIFICATION.md`.

Validation: Final validation after all changes: 396 backend tests passed, including the directional-block guard. Eleven frontend card checks passed. Isolated production build including TypeScript passed. Main project build hung and was cancelled; its own stuck processes were stopped. The isolated, verified production output was then copied into frontend/build (excluding cache/lock); BUILD_ID is Xg0mBqyT3tH-qhQ6Sn8Zw. The new backend is not yet in the running managed copy. Normal-app activation completed after user launcher confirmation on 5 November 2026. Preview browser visibly shows the new conditional-check heading and entry-fill/costs limitation. Frozen TCS /report API returned 200 with all three corrected engine versions 1.0.1.

Activation proof: seven managed backend files match source SHA256; running API /report returned corrected structure/FVG/OB 1.0.1. Normal frontend on port 3010 visibly shows Conditional stop / target check, entry-fill/costs limitation, and no-later-confirmed-candles notes. Saved activation-verification.json, TCS-managed-api-response.json and conditional-check-daily-app.png in the evidence directory. This completes deployment verification only; external TradingView/LuxAlgo parity and execution-aware trade backtesting remain unverified.


## Persistent execution-aware paper history — 5 November 2026

The earlier conditional-only limitation is now supplemented with a frozen-plan PostgreSQL paper ledger. New selected non-conflicting ready candidates retain observation time, plan geometry, source basis, assumptions and candidate gates; identical refreshes are idempotent. New eligible confirmed candles update hypothetical next-bar-open outcomes without replacing old plans. Gap/SL/target ordering, minimum entry RR, unknown fees, explicit per-leg turnover costs and adverse slippage are handled. Same-bar ambiguity remains unknown. Candle revisions, source changes and missing history fail closed for active plans. This is not actual broker fill verification or a portfolio backtest.

Migration d0e2f4a6b892 applied. New read-only /paper-history supports pagination/offline access; /execution-replay models supplied evidence with explicit assumptions and cannot place orders. UI includes Saved paper plans, original SL/target, simulated entry/exit, gross/net per share and Costs not set. No new background worker was added.

Validation: 420 backend tests, 11 frontend checks and isolated production build/TypeScript pass; real PostgreSQL persistence/query and TCS browser preview checked. Five stocks × five historical cutoffs produced 40 selected candidate scenarios, replayed under unknown-cost and illustrative 5-bps assumptions. Historical source retrieval/adjustments/context are not point-in-time certified, and overlapping plans are not aggregated into a win rate.

Strict TradingView input recheck completed with INPUT_MISMATCH: 0/9 full OHLC matches in saved TCS 15m observations, aligned on candle start, no missing aligned bars, exact reference volume unavailable. Original SMC rules differ as previously documented. Thus neither TradingView parity nor actual fills/fees are certified. Detailed evidence: /Users/jaimin/Documents/Codex/LuxAlgo-research-sources-2026-11-04/execution-replay-2026-11-05/VERIFICATION.md.

Verified frontend build copied to main build directory (8lrfZ1wlzN0SVtfkthchl); new backend activation in the normal managed app completed and verified after the user launcher restart on 5 November 2026.

Final activation proof (5 November 2026): all six checked runtime files match source SHA256, database health is OK, running /paper-history returns AVAILABLE, and the running /execution-replay response exactly matched an explicit synthetic slippage/cost fixture (not a real trade, no paper-ledger insert). Browser on the normal port 3010 visibly shows Saved paper plans, Waiting For Next Bar, Costs not set and a Gap Invalidated Before Entry simulation. Updated history and stamps are in daily-app-activation.json; screenshot saved as saved-paper-plans-daily-app.png. Actual broker fills and TradingView indicator parity remain unverified; no orders were sent.


## 2026-11-05 — simple closing-price support/resistance

User selected the BabyPips repeated-turning-point zone approach. Implemented `closing-zones-1.0` as the primary Trend stock view; details in `SIMPLE_SUPPORT_RESISTANCE.md`. Cards and shaded bands project one canonical selection. Advanced structural/SMC/paper studies remain explicitly separate and collapsed; no simple-zone trade-plan claims. Old local DecisionRibbon selection and legacy stock-level fallback are absent from the primary simple view. Index branch unchanged.

428 backend tests, 13 frontend checks, production build and preview API/UI passed; five-stock/25-frame audit and 13,469 prefix comparisons passed. Daily-app launcher activation COMPLETE: backend source/runtime hashes match; API/database/frontend healthy; five timeframe selections checked and Daily/H1 bands visually match the cards. Evidence: `/Users/jaimin/Documents/Codex/LuxAlgo-research-sources-2026-11-04/simple-sr-2026-11-05`.
