# Shared F&O workstation

Latest restriction status: [official ban/MWPL implementation and rollout evidence](research-audits/fno-restrictions-implementation-2026-10-30.md). Earlier statements below about the feed being unavailable describe the historical interaction review.

Implemented 29-10-2026. Route: `/fno`.

## Display contract

- The workstation reuses `FoDataTab`, its Research endpoint, cards, expiry table and histories. It does not recalculate metrics in the browser.
- Its current futures table reads the same `/api/home/fno-live` cache as Home. Its closing table reads the same `/api/home/overview` projection. Live quotes and imported closing records are explicitly distinct observations.
- The shared `HomeOptions` component renders index chains on both surfaces, including Max Pain. Current index chains remain bounded by the existing source coverage (Nifty/BankNifty nearest listed expiry).
- Stock Research detail remains imported EOD data, not stock live option-chain coverage.

## Shared calculations

`app/domains/option_metrics.py` owns paired-chain PCR, largest OI concentrations, deterministic minimum-payout arithmetic, EOD projection and input fingerprinting. Research EOD options and Home closing options use the same dated projection. Provider live index chains use the same arithmetic after source validation. Canonical Research V2 Max Pain delegates the minimum-payout arithmetic too.

Max Pain uses the returned strike universe; listed-strike coverage is not independently proven. Missing legs, invalid OI and all-zero OI suppress the metric. Zero OI is retained as an observation. Equal payouts choose the lowest strike. No monetary payout is exposed without normalized OI quantities. Max Pain is descriptive, not a target or trade trigger.

Historical PCR skips Max Pain work, preserving shared PCR validity/precision without quadratic payout work for every historical session. Snapshot IDs include date/time, identity, expiry and OI inputs; live and EOD snapshots are not forced equal.

`app/domains/fno_metrics.py` owns futures percentage changes and previous-session lookup. Classification delegates existing canonical materiality thresholds before rounding. Home closing and Research compare the same contract against the verified previous exchange session; absent baselines remain unavailable. Historical Research buildup excludes expiry transitions and missing-session gaps. Current Home acquisition retains its additional timestamp/reference gates.

The Research options spot field now reads a same-date cash close; a futures close is no longer labelled spot. Fixed PCR directional badges and legacy rollover conviction badges are not presented by the reused detail view. Canonical context verdicts remain separately labelled when supplied by stock Research.

## Scope boundaries

This wiring does not create an intraday chain archive, acquire paid history, add IV rank/percentile without comparable history, or introduce orders, scanner schedules or Telegram sends. Existing download settings are unchanged. Additional technical logic remains a future user-defined input.

Backend tests cover live/EOD parity, actual Research-loader/Home parity, snapshot identity, missing versus zero observations, deterministic ties, invalid OI, expiry identity, threshold boundaries and previous-session resolution. Browser verification with live data remains dependent on running local services and a valid provider connection.

## Runtime verification — 29-10-2026

The user relaunched the regular app. Verified healthy production website on 3010, API on 8021, OAuth callback on 8020, and PostgreSQL on 5440. The broker connection was active. Temporary verification services were stopped after testing.

- Compared all 218 stored stock-futures closing rows against the Research loader: zero value/classification mismatches.
- NIFTY and BANKNIFTY Home versus Research reports matched date, expiry, PCR, Max Pain and snapshot IDs.
- 28-10-2026 NIFTY: PCR 1.044, Max Pain 22,700. BANKNIFTY: PCR 0.935, Max Pain 55,500. These are dated closing metrics, not live predictions.
- Reimported the complete validated 28-10-2026 official file: 35,033 rows, 218 stock-futures symbols. Raw source is saved in the workspace `data/nse-fno/` archive.
- RELIANCE has 41 returned strikes and only 38 paired strikes in the available imported chain. PCR/Max Pain correctly remain unavailable under the conservative completeness policy; no missing leg was invented.
- A direct read-only after-market broker probe returned paired index chains and calculated PCR/Max Pain successfully. This verifies source access and parsing, not intraday freshness.
- The regular `/fno` page rendered actual records and Max Pain cards without browser errors. Changing to current-session mode after the close correctly withheld current values.
- The 29-10-2026 final official file returned HTTP 404 at verification time. Open-market acquisition/freshness cannot be claimed verified while the exchange session is closed. The existing publication/session gates remain active.

Screenshot: `/tmp/jovado-fno-verified.jpg`. No scanner scheduling or Telegram sends were triggered by verification.

## Open-market verification — 30-10-2026

Verified production APIs and the actual Home/Workstation browser views at approximately 10:20–10:29 IST. Upstox was connected. Independently recalculated all 216 initially available current futures, then all 217 available in the final snapshot: zero arithmetic/classification mismatches. Refresh changed price/OI for 215 matching contracts. SAIL remained excluded because the direct provider last-trade observation was from 29 October; KAYNES became usable on the next refresh after a fresh trade observation.

Live Nifty and BankNifty paired chains independently reproduced PCR and minimum-payout Max Pain. All 218 imported closing futures matched actual production Research endpoint responses. Both index closing chains also matched Home and Research exactly, including snapshot IDs. RELIANCE's 38/41 paired-strike limitation correctly suppressed its imported PCR/Max Pain. The implemented open-market verification is complete within the source boundaries above; no live stock-chain acquisition or new feature was added.

Evidence: [verification report](/Users/jaimin/Documents/Codex/2026-09-04/jovado/docs/research-audits/fno-live-verification-2026-10-30.md).

## Workspace interaction update — 30-10-2026

Position group buttons now filter the table, with counts from the selected observation. Symbol search, available-expiry filter, source review-priority filter, rollover-window filter, numeric sorting and reset combine in one view. These controls consume existing source classifications without calculating another positioning score. Missing numerical values sort last. Closing records without priority remain explicitly not assessed.

Stock names link directly to the existing Research F&O tab, with escaped stock symbols. A separate Preview below action selects the embedded shared Research component. Current quote time is shown in IST where supplied; closing rows do not imply intraday quote freshness.

Validation: three filter/navigation unit checks, TypeScript, production build and focused ESLint passed. Browser verification against actual imported data showed 218 total records, 23 Long buildup and 2 Long unwinding records. Combining Long buildup with BAJ search returned BAJFINANCE and BAJAJFINSV in descending OI-change order. Clicking MANKIND opened its Research F&O cards and history. Changes are built in the source workspace and reviewed on port 3012; the installed everyday app still needs its launcher update.

Ban/MWPL is explicitly unavailable in the workspace pending official source integration. It must not be inferred from these filters, quote availability or review priority. See the ban closeout audit for the missing shared source layer.

Resumed browser verification at approximately 11:26–11:27 IST: current-session view loaded 211 usable contracts, with individual quote times displayed in IST. Combining MANKIND search with the UNAVAILABLE priority filter retained its genuine current row and displayed the source's Unverified label. This does not indicate missing quote data or ban clearance. Screenshot: `docs/research-audits/fno-workspace-filters-2026-10-30.png`.
