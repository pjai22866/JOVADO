# Data Health and Downloads review — 29-10-2026

## Verified against real data

- Website and API were reachable on 3010/8021; PostgreSQL was healthy.
- Latest cash date: 29-10-2026, 3,435 rows. Delivery present for 3,188 rows (92.8%); 247 missing observations remain explicit.
- RELIANCE cash-view OHLC, volume and delivery matched the canonical PostgreSQL row exactly.
- F&O underlying candle job: completed for 29-10-2026, 436/436 symbol/timeframe pairs. This does not certify live futures/option-chain data.
- Separate futures/options OI reference: 28-10-2026 at audit time; it must not inherit the candle job's green status.
- The daily market pipeline was still running for 29-10-2026. Last completed batch and source archive were dated 28-10-2026. Existing daily jobs were not restarted or duplicated.
- Financial worker advisory lock and advancing attempts confirmed active collection. At 19:07 IST the visible snapshot showed 1,724 queued, 851 partial, 145 unavailable and 5 retry out of 2,725 tracked instruments. Counts continue changing.
- At that snapshot: 1,012 source captures, 19,340 statement versions, 853 instruments with saved values and 173 report PDFs. A capture is not a complete financial history.
- Checked all 976 capture records and 173 report PDFs present at the file-audit snapshot against archive paths and SHA-256: no missing/corrupt files found. Collection continued after that snapshot.
- Official issuer pilot ledger: 174 downloaded files, including a non-PDF source file, plus one blocked source. Ledger currently covers HDFCBANK, LT and TCS. Documents are separate from reviewed/imported financial numbers.
- Seven database backup files were present. Existing restore proof is dated 23-10-2026 and only proves that tested archive, not every newer backup.

## Corrections

- A currently running daily batch is shown as pending/processing, rather than calling newly imported prices stale or reporting the unfinished run as failed.
- A successful old daily run cannot certify a newer cash session. Last completed refresh is shown separately from the current run.
- F&O readiness checks the run date, stored candle date and all expected verified pairs. A separate OI-reference component is shown and participates in F&O readiness.
- Index readiness requires the expected session; equal old cash/index dates alone do not certify current output readiness.
- Older unfinished daily runs superseded by a later completed run are displayed as interrupted, without rewriting historical records.
- Saved NSE source files require matching checksum/recorded size before receiving the verified-file status. During processing, the screen explicitly dates the last completed source archive.
- Financial status now exposes collection lock/progress, last attempt, due work, queue totals, sample histories and a separate official-document pilot ledger. Refresh failures retain counts with an explicit stale-observation message. Requests have timeouts and resume on visibility changes.

## Validation and boundaries

Backend suite: 842 passed, 3 skipped. Frontend suite: 53 passed. Production build, TypeScript and targeted lint passed before final copy-only clarification of run notes. Preview browser rendered actual database counts, refreshed download progress, and recorded no console errors.

No scanner wiring, Telegram send, paid data activation, provider-access bypass or forced duplicate worker was introduced. Download completion and completeness are distinct: pending queue work, limited provider history, missing delivery records and blocked issuer sources are not marked complete.

The regular app needs its launcher refresh to load these changes; source/preview verification does not by itself prove deployment. A launcher refresh was requested in this chat. Verify production endpoints expose `collection` and `last_completed_refresh` before calling deployment complete.

## Production closure — 30-10-2026, approximately 06:20 IST

The user relaunched JOVADO. Both production endpoints and the browser now expose the new health fields (`checked_at`, `last_completed_refresh`, financial `collection` and `official_downloads`); the browser reported no console errors.

The first financial queue pass has finished: 2,727 tracked instruments, zero queued, zero retry and zero currently due. Current outcomes: 2,361 partial, 363 unavailable and 3 identity review. There are 2,743 source captures and 53,533 statement versions. This closes first-pass acquisition, not five-year statement completeness.

The 29-10-2026 daily run completed at 19:40:41 IST. Its F&O reference gap was repaired during closure by downloading and validating the now-published 29-10-2026 NSE archive: 32,621 rows, including 218 stock-futures symbols. Archived SHA-256: cb2dc239fad84efa1977c4925b3f0c4882fc8e94426dc94e9bb73cc608de7054. Current-date official OI reference is now available without changing scanner wiring or sending notifications.

The production UI screenshot is `/tmp/jovado-download-health-production.jpg`. Operational verification and deployment are complete. Remaining source limitations are the explicit partial/unavailable/identity-review histories and the one blocked issuer source; these are not labelled completed data.

Final production check returned READY with all four reconciliation checks PASS and all eight core components READY. Coverage gaps remain explicitly visible: 247 current cash records without delivery, 63 current stocks without a completed seasonality month, and GCD history/eligibility limits. READY certifies the core operational checks, not universal per-symbol history completeness.
