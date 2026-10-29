# Growth and valuation: first implementation stage

Date: 29 October 2026. Version: `jovado-peer-research-v2`.

## Delivered

- Eight consecutive calendar-quarter windows, with latest four versus preceding four. No adjacent-quarter substitution or annual/YTD amounts masquerading as quarters.
- Revenue TTM YoY and diluted EPS TTM YoY. EPS needs explicit per-period comparability review; a provider field alone is not evidence of split/bonus adjustment.
- Local P/E from a completed NSE session close and verified quarterly EPS. Local P/B from recent parent equity and ordinary shares reviewed through the quote date. Current share count is never inferred from weighted-average diluted shares.
- A fixed, complete peer cohort, matching industry, financial model, source family, accounting standard, reporting basis, currency, financial period and price session. Valuation also matches balance period.
- Growth weights: EPS 60%, revenue 40%. Valuation first release: P/E 60%, P/B 40%. Minimum five **other** eligible companies. These are explicit provisional product choices, not a claim of calibrated predictive quality or replication of another website.
- Rank formula: `100 * (number below + 0.5 * number tied) / peer count`; valuation inverts this rank. The subject is excluded. No missing-input reweighting. Every included peer, excluded peer/reason, median, metric score and weighted contribution is returned.
- Annual growth/CAGR retained as separate, unscored context. Provider P/E, P/B, EV/EBITDA and P/S retained as separate, unscored context. Other three financial-health cards retain the provisional v1 checklist rules.
- Read-only API and UI expose source, financial and price dates, quarter coverage, original inputs, pending reasons and exact recent-quarter/annual-history collection requirements.
- The existing collector now records research-readiness requirements alongside download coverage. A provider-success result does not mean a score is ready.
- Reviewed issuer imports can carry discrete-quarter/EPS/share-count review evidence. Evidence notes are required; future share-verification dates and metadata for unrelated periods are rejected. Source reports and reporting standards remain separate partitions.

## Actual pilot observations

| Company | Saved quarter dates in its latest eight-quarter window | Missing revenue observations for recent eight-quarter target |
|---|---:|---|
| TCS | 5/8 | Sep 2025, Mar 2025, Dec 2024 |
| LT | 6/8 | Sep 2025, Mar 2025, Dec 2024 |
| HDFCBANK | 2/8, latest Jun 2025 | Sep 2026, Jun 2026, Mar 2026, Dec 2025, Sep 2025, Dec 2024 |

LT has a saved Mar 2025 column without the required revenue observation: dates and usable values are deliberately counted separately. HDFCBANK's displayed historical window is stale; the download list independently targets recent quarters.

Growth/valuation pilot scores remain withheld. Provider statements do not declare consolidation basis/accounting standard, EPS adjustment review is absent, histories are incomplete, and fully verified comparable cohorts are not available. A pending score is the expected result, not an instruction to fill gaps with estimates.

The JSON pilot artifact contains the full saved-data audit, candidate exclusions and download requirements. It is an evidence snapshot, not a permanent statement of queue coverage.

## Verification

Backend arithmetic, safety gates, importer and persistence tests; actual saved-data pilot; frontend unit checks, targeted lint and production build. No screenshot/interactive visual verification is claimed.

## Remaining stages

1. Acquire and review the missing issuer quarterly results for the pilot, including EPS adjustment evidence and reporting basis. Existing issuer annual imports are not silently blended into provider history.
2. Complete a verified same-industry cohort of at least five other companies; verify ordinary shares through the price date. Broad classification such as construction may still need a narrower business-model review before use.
3. Reconcile local ratios with issuer disclosures and provider context. Review acquisition/restatement effects and publication dates. Calibrate weights/coverage rules across industries and historical samples.
4. Add bank/NBFC/insurer-specific operating models; bank growth deliberately remains pending. Add independently reconciled EV/EBITDA, cash-flow valuation and reliable forecast inputs separately.
5. Historical valuation percentiles need point-in-time filings and corporate-action-aware prices; today's EPS must never be applied retrospectively. Intraday ratios and live recalculation are not part of this completed-session implementation.

The source implementation is ready for the normal JOVADO runtime update. The already-running installed app and background worker were not restarted or declared updated by this change. Older queued captures may lack the newly added readiness metadata until refreshed. No paid source or stock recommendation service was enabled.
