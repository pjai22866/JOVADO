# Financials: official statement import and remaining coverage

Checked 30 October 2026, approximately 19:44 IST. This is a development and data-verification checkpoint, **not a declaration that Financials or five-year coverage is complete**.

## Delivered

- Archived NSE plain-XBRL company totals can now populate the persistent Financials statement store. Original bytes and hashes remain available; provider partitions are preserved.
- Identity requires the exact symbol and current official equity-master ISIN. Legacy BSE-taxonomy XML without an ISIN can use the explicit ISIN in its archived NSE index record. Historical ISIN/symbol changes are held for review.
- Consolidated and standalone reporting, currency, accounting-standard groups, period dates and individual fact provenance stay separate. Consolidated parent PAT is distinct from group PAT including minority interests.
- Numeric `decimals` and display labels such as crore/lakh do not rescale a raw INR XBRL amount. EPS remains INR per share.
- Six/nine-month cumulative income and cash flow have their own YTD views. They do not become discrete-quarter observations. Annual balance classification requires supporting annual statement context; a misleading interim “financial year end” header cannot establish an annual period. The history reader also guards already saved interim snapshots.
- Default Financials statements and their financial-health inputs select the same official partition where available. Users can select a saved provider partition explicitly. Cross-currency comparisons are refused.
- Data Health now separates NSE originals, BSE originals and the normalized statement ledger. Document counts do not imply complete periods or score readiness.
- A durable import ledger makes reruns idempotent. Unsupported files retain a reason. Already held files are not repeatedly retried unchanged. Mapping upgrades use versioned evidence; no historical source capture is purged.
- A one-shot worker waits for the active NSE collector to stop, then imports newly available supported filings and takes a CRC-verified local evidence backup. The backup includes the normalization SQLite snapshot and saved capture JSON. It is not an off-device backup or a PostgreSQL restore test.

## Actual data checkpoint

At the import checkpoint: **12,944 documents imported for 1,871 symbols; 16,356 documents held for review**. Counts represent filing documents, not unique complete reporting periods.

The 2,727-instrument inventory snapshot contains:

| Result | Instruments |
| --- | ---: |
| Supported official statement history imported, still partial | 1,871 |
| No supported official statement partition imported yet | 513 |
| Exact match in official ETF list; company statements not applicable | 343 |

The snapshot is saved locally at `data/financials/verification-2026-10-30/normalized-statement-coverage.json`. It was produced while collection was active; additional downloads/imports change these counts. ETF classification here is an audit exclusion, not a silent update of the application instrument master.

At approximately 19:44 IST the NSE original ledger held 30,110 downloaded, 2,107 queued, 878 identity-review, 135 data-review and 69 source-unavailable documents. BSE held 1,557 downloaded and 68 data-review documents. Both collectors download only the selected structured filings, not additional PDFs.

Incremental checkpoint at 19:46 IST: 13,353 documents imported for 1,928 symbols, with 16,857 normalized-document review holds. NSE originals: 30,227 downloaded and 1,986 still queued. The earlier per-instrument inventory remains a dated snapshot rather than a live count.

## Verification

- Focused financial, source-collection and persistence suite: 82 tests passed, including explicitly enabled local PostgreSQL integration tests. Additional changed-test run passed after adding interim-balance and backup-ledger cases.
- Production frontend build and focused ESLint checks passed.
- Real imported APIs checked INFY, LT, HDFCBANK and 20MICRONS. INFY September 2026 revenue is INR 492,440,000,000 (₹49,244 Cr), parent PAT INR 78,230,000,000, and April–September operating cash INR 189,580,000,000 (₹18,958 Cr). Cash remains cumulative YTD.
- Browser checks verified automatic official-source selection, separate YTD start/end dates, ₹ crore display with unscaled EPS, rejection of INR-vs-USD provider comparison, and live Data Health ledger counts.
- Re-running the four-company apply pilot processed zero additional files, confirming ledger idempotence.
- Read-side guard checked against actual BHAGERIA and GILLETTE interim snapshots; unsupported September/March interim balances are excluded from annual history.
- Mid-run original-file audit checked 32,724 archived document records with zero integrity failures. This does not certify the later downloads or financial comparability; the waiting finalizer checks those when collection stops.
- The regular 8021 runtime returned the previous status schema while the 8023 source preview returned the new official download/import status. Installed-runtime verification is therefore still pending the requested launcher update.

## Remaining work — do not silently fill these gaps

### Final collection and runtime update, 20:30 IST

The selected NSE original-download queue finished with **zero queued** documents: 32,111 DOWNLOADED, 973 IDENTITY_REVIEW, 145 DATA_REVIEW and 70 SOURCE_UNAVAILABLE. BSE remained 1,557 DOWNLOADED and 68 DATA_REVIEW. The final original audit checked **34,854 document records**, passed integrity checks, and produced a verified local backup.

The one-shot final import completed with **14,217 IMPORTED files across 2,056 symbols**, and 17,894 normalized-document REVIEW holds. Its additional local evidence backup includes the normalization ledger and capture files; ZIP CRC verification passed. These are final selected-run counts, not complete five-year coverage or approved EPS comparability.

The Desktop shortcut was repaired to show the maintained startup script in Terminal and launch the registered browser. Opening the actual Desktop shortcut reached `JOVADO is ready` and visibly opened the normal Home dashboard in Chrome. The installed 8021 API now serves the new official download/import status (HTTP 200, approximately 0.73 seconds) and consolidated official INFY statements (HTTP 200). The earlier installed-runtime deployment blocker is resolved; data-review gaps below remain.

1. **Completed for the selected run:** download queue, final import, original integrity audit and local backup. Source-unavailable or held records remain unresolved.
2. Resolve held raw documents and normalized documents separately. Main normalized hold reasons are conflicting duplicate facts, historical identity mismatch, owner/group-PAT reconciliation failure, and disagreeing company-total contexts. Some files have no supported totals. Existing raw files are retained as evidence.
3. Add reviewed support for older source taxonomies/ambiguous filings and BSE inline-XBRL transforms before claiming five-year coverage. BSE original HTML is archived but is not treated as a plain XML instance.
4. Review split/bonus EPS comparability and dated outstanding share counts. Do not enable TTM EPS, P/E, P/B or peer scores by equating a download with this review.
5. Complete bank/NBFC-specific mappings and standards where source filings do not declare the standard. Bank total income must not be mislabeled non-financial operating revenue.
6. **Completed:** installed runtime updated through the repaired Desktop launcher; normal Home browser and installed Financials API verified. Broader five-year data readiness is still not certified.

## Operations

Importer: `backend/app/engines/data/jobs/import_official_financial_xbrl.py`.

It is read-only unless `--apply` is supplied. `--wait-for-downloads` is bounded one-shot follow-through, not a recurring scheduler. `--backup` creates a local evidence backup after an apply run without runtime errors. A stopped/failed download run can still leave queued documents: inspect both ledgers and the final audit.

Current follow-through log: `data/financials/download-runs/normalization-after-downloads-2026-10-30.log`. Final original integrity audit: `data/financials/official-collection-final-audit.json`. Import report: `data/financials/official-normalization-status.json`. No scanner or Telegram work is included.

References: [NSE XBRL information](https://www.nseindia.com/static/companies-listing/xbrl-information), [NSE securities available for trading](https://www.nseindia.com/static/market-data/securities-available-for-trading), [XBRL decimals/precision guidance](https://www.xbrl.org/WGN/precision-decimals-units/WGN-2017-01-11/precision-decimals-units-WGN-2017-01-11.html).
