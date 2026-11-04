# Financial downloads and missing-data verification — 30 October 2026

## Outcome

Existing official collection had stopped after three consecutive read timeouts. Reverified the archived evidence before resuming: **29,958 original-document records checked, zero checksum/sidecar failures**. The existing 712,846,201-byte recovery ZIP matched SHA256 `6733b0340e3b7d9ce23acb99dba0c79f2a80deb079aa60463ae99f0ec6409658`; full ZIP CRC validation passed. Counts are ledger document records, not certified unique reporting quarters.

Only the three ReadTimeout records were manually returned to QUEUED, with their previous states/reasons retained in a local resume audit. The same manifest resumed with **4,911 selected downloads outstanding**. All three formerly timed-out originals subsequently downloaded successfully. Access blocks, HTTP 404s, identity mismatches and schema holds were not released. No new PDFs were requested.

The resumed low-rate one-shot worker uses the existing single-worker lock, finite time limit and failure circuit. A one-shot finalizer is waiting for collection to stop; it will recheck evidence and produce another verified local recovery ZIP. Neither job is a newly installed recurring schedule. Queued files can remain if a source fails again; the final audit keeps that count explicit. At the observed successful rate the remaining batch needs roughly 1.5–2 hours; this is an estimate, not a completion guarantee.

## Dated inventory (18:51 IST, before later download progress)

The source inventory contains 2,727 instruments. A fresh exact-symbol comparison against the official NSE ETF list found **343 ETF members**. Company income/balance/cash-flow targets are not applicable to those ETF units. There were zero NSE financial-file queue entries for these 343 symbols, so no running manifest was altered or unnecessary reports requested. The app's security master was not silently rewritten.

| Next action | Instruments |
|---|---:|
| Raw collection present; metric/statement review remains | 1,850 |
| Source document, identity or schema review | 191 |
| Official ETF: company-financial target not applicable | 343 |
| Remaining identity/instrument review | 7 |
| Source discovery or old-symbol reconciliation | 23 |
| Selected document downloads in progress | 313 |

These mutually exclusive action groups sum to 2,727 and describe the timestamped queue. 2,033 instruments had at least one successfully parsed official structured document at that point; this is not complete Financials coverage. Period-by-period raw-filing gaps are listed locally. BSE's limited current index window is not certified older-history coverage. Missing recent targets are collection gaps, not accusations of late filing.

The 23 remaining source-discovery/reconciliation symbols are BONFIG, FUSIONCX, GFSTEELS, GSPLTRANS, HDFIRE, ICICIPRULI, JPL, MANIKA, MONEYVIEW, ORIENTCABL, PARASHLTH, PRIORITY, SBIBPB, SBIETFCON, SBIETFIT, SBIETFPB, SBIETFQLTY, SBINMID150, SETF10GILT, SILLYMONKS, SMT, TONBO and ZETWERK. Some are potentially old ETF/security symbols; do not treat all 23 as companies lacking reports or start blanket PDF downloads.

The official symbol-change list supplied direct old/new-symbol references for 709 held documents across 76 symbols. These are review candidates, not approved aliases or proof of financial comparability. Preserve old originals and verify issuer identity, effective date, reporting basis and relevant corporate actions before accepting them.

## Saved-data versus calculation readiness

Read-only checks against the everyday app confirmed that raw official collection has **not** been silently imported into the Financials table. TCS has its prior reviewed consolidated imported partition plus a separate Yahoo partition. LT and HDFCBANK still expose Yahoo partitions with UNDECLARED basis. INFY's saved Yahoo partition is USD. Newly downloaded INR reports cannot be mixed with these partitions or relabelled as the same currency/basis.

Before claiming Financials complete, review company identity, units/rounding, annual versus discrete-quarter/YTD periods, consolidated versus standalone basis, parent-attributable profit and EPS corporate-action comparability; map the relevant P&L, balance and cash-flow facts into their verified statement streams. File presence for a fiscal period does not prove those metrics are complete. Existing scores remain gated by their saved-data requirements.

## Evidence and operation

- Local verification folder: `data/financials/verification-2026-10-30/` — `summary.json`, `missing-data-by-stock.json`, `official-alias-review-candidates.json`, `official-reference-sources.json`, `timeout-recovery-results.json` and downloaded reference CSVs.
- Pre-resume integrity audit: `data/financials/financial-resume-verification-2026-10-30.json`.
- Download log: `data/financials/download-runs/structured-resume-20261030T131930Z.log`; PID recorded in `structured-resume.pid`.
- Waiting finalizer log: `data/financials/download-runs/financial-resume-finalize-2026-10-30.log`; PID recorded in `financial-resume-finalize.pid`.
- Latest run outcome will be in `data/financials/official-collection-final-audit.json`; raw files and these local evidence files remain ignored by Git. Stock-level inventory above is timestamped and must be regenerated after queue completion.
- [Official NSE security/ETF and symbol-change download page](https://www.nseindia.com/static/market-data/securities-available-for-trading), [ETF CSV](https://nsearchives.nseindia.com/content/equities/eq_etfseclist.csv), [symbol-change CSV](https://nsearchives.nseindia.com/content/equities/symbolchange.csv). Source URLs, retrieval times and SHA256 are retained locally. Their exact-symbol matches were used only for this audit.

No canonical numerical imports, score approvals, app-master corrections, scanner runs or Telegram messages were performed. Keep the Mac and internet available for the current transfer. The backup remains on the same disk; it is not an off-device backup or a PostgreSQL restore test.
