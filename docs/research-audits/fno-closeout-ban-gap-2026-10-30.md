# F&O closeout audit: ban awareness — 30 October 2026

Historical audit finding. Superseded for source implementation by [restriction implementation and verification](fno-restrictions-implementation-2026-10-30.md); installed-runtime rollout is tracked there.

Read-only implementation review requested after the open-market verification. No application code, scheduler, scanner or Telegram behavior was changed.

## Finding

The application does not currently acquire or expose an official F&O securities-ban status or MWPL/FutEq utilization. Searches across backend code/models/migrations, frontend types/components and operational scripts found no ban-list collector, persisted ban reference, MWPL input, ban-status endpoint field or UI warning. The saved production current-futures response examined from the preceding live verification also had no ban/MWPL/restriction fields.

Existing eligibility checks do not answer whether a security is in ban. Research's `is_fo_eligible` checks presence in the latest imported F&O dataset. Canonical Research eligibility can use the Upstox instrument master. Home current futures use active contracts and stored session baselines. A correctly identified, fresh quote can therefore be displayed and classified without the system knowing the security's ban status.

The previous open-market verification established quote refresh, arithmetic and same-observation agreement. It did not establish trading-restriction awareness. A positioning group or a review-priority label must not be interpreted as confirmation that fresh positions may be opened.

## Official source requirements

- [NSE derivatives reports](https://www.nseindia.com/all-reports-derivatives) lists securities-in-ban and combined delta-equivalent OI reports.
- [NSE Clearing position limits](https://www.nseclearing.in/risk-management/equity-derivatives/position-limits) links the official ban file and describes next-trade-date applicability.
- [NSE Clearing FAQ, updated 14 January 2026](https://www.nseclearing.in/sites/default/files/2026-01/Recent_changes_in_Equity_Derivative_segment_focusing_on_position_limits,_Limit_Monitoring,_and_Securities_in_Ban_Period.pdf), question 9, specifies the market-wide Futures Equivalent OI test above 95% MWPL for entering ban and 80% MWPL for resuming normal trading. Question 10 describes the delta-adjusted position-monitoring framework.

Consequently, one expiry's futures OI, raw summed option OI or the app's PCR cannot determine official ban status. Use the published ban list as the restriction authority. MWPL utilization must retain the official report's definition, units, date and exchange scope, especially under the FutEq framework. This audit did not establish today's list of banned securities.

## Required before closing the current F&O scope

1. **Dated official ban collection and history.** Retain source URL/checksum, publication/reference date, effective trade date, retrieval time and daily symbol membership. Refresh through the existing data pipeline and do a bounded pre-market catch-up. Missing, malformed or stale data must be UNKNOWN/STALE, never implicitly NOT_IN_BAN. A valid explicitly empty/NIL list must remain distinguishable from a failed download.
2. **One shared status projection.** Expose ban status separately from F&O membership/contract eligibility and quote availability. Home, Workstation and Research should consume the same dated reference. A banned security may still have genuine quotes and OI, so retain analysis while clearly displaying the restriction; do not relabel it as removed from F&O.
3. **MWPL context and review priority.** Show official utilization only when the matching FutEq/limit report is available and comparable. A known ban should be visible on the relevant stock/card and affect the existing review-priority explanation so a reassuring priority label is not mistaken for restriction clearance. Missing MWPL figures must remain unavailable rather than estimated from one contract.
4. **Data Health and recovery.** Show ban feed freshness/effective session, source failures, last valid observation and next bounded retry. A broken source must not produce a green ban-clear indication. Do not send new notifications without the user's requested wiring.
5. **Acceptance checks.** Verify actual official files against the app, same-stock status agreement across surfaces, ban entry/exit, holiday/next-session applicability, stale/missing/empty/NIL source handling, malformed content and source failure. Separately reconcile active-contract master membership with imported coverage so newly introduced/removed stocks are not confused with missing data. The existing Research eligibility gate is imported-row presence, not a persisted entry/exit event tracker.

## Existing source limitations to retain visibly

- Stock Research detail is imported EOD; live option chains currently cover the implemented index scope. Broader live stock chains are an expansion, not something verified by the existing live check.
- RELIANCE's verified imported sample had 38 paired strikes out of 41 returned strikes. Keeping PCR/Max Pain unavailable is correct; source-completeness review remains open, and absent legs must not be fabricated as zero.
- Provider OI has no independent tick timestamp, and full listed-strike coverage is not certified. These limits remain in the display.
- Intraday chain archives, IV rank/percentile, additional technical logic and paid history are separate future scope. Scanner redesign/wiring and Telegram integrations remain deferred as the user requested.

Closeout decision: **core quote/calculation verification passed; restriction awareness is incomplete.** Finish the official ban/status layer and its verification before describing the F&O section as complete.

## Implementation evidence

- [Research imported-data eligibility](/Users/jaimin/Documents/Codex/2026-09-04/jovado/backend/app/engines/research/fo_data.py:36)
- [Canonical F&O eligibility states](/Users/jaimin/Documents/Codex/2026-09-04/jovado/backend/app/domains/research_v2/fno_context.py:26)
- [Current futures projection](/Users/jaimin/Documents/Codex/2026-09-04/jovado/backend/app/services/home_fno_live.py:186)
- [Frontend F&O snapshot contract](/Users/jaimin/Documents/Codex/2026-09-04/jovado/frontend/src/types/stock-profile.ts:846)
- [Prior live-verification evidence](/Users/jaimin/Documents/Codex/2026-09-04/jovado/docs/research-audits/fno-live-verification-2026-10-30.md)
