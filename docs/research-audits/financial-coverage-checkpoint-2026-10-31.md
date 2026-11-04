# Financials coverage checkpoint — 31 October 2026

## Delivered and verified

The remaining supported statement imports, gap inventory, downloadable audit files and installed-app verification are complete for the saved 30 October source selection. **This does not certify complete five-year Financials coverage or all valuation/growth inputs.**

- NSE: 24,115 filing documents mapped from 32,111 parsed originals, for 2,125 symbols. This replaces the earlier 14,217-file mapping result without deleting old source captures.
- BSE: 332 additional plain-XBRL documents mapped after strict BSE code and ISIN checks. An absent NSE ticker or explicit `NOTLISTED` is allowed only for the BSE adapter, with exact archived exchange search/index identity. It does not create a fictitious NSE ticker in source evidence.
- Combined current mapping: **24,447 IMPORTED documents for 2,144 symbols**, **9,221 REVIEW documents**. Of the imported files, **8,552 retain withheld inputs/context groups**; an imported document is not necessarily a complete statement.
- Original-download queues are empty for this selected run. Unavailable/held source records remain held.

## Corrections to statement mapping

1. Repeated unmapped cash-flow disclosures no longer block unrelated supported statement facts. Supported conflicting duplicates still fail validation.
2. Standalone PAT is not reconciled against consolidated owner/minority attribution fields.
3. If consolidated profit attribution fails reconciliation, profit and EPS inputs for that context are excluded. Other independently supported inputs may be retained. No missing/conflicting amount becomes zero.
4. Conflicting company-total contexts with identical reported dates are excluded together. Independent periods or balance-sheet contexts can survive. Their exclusions remain in the source capture.
5. Annual balance sheets need supporting annual statement periods. Interim headers cannot establish an annual period. YTD income/cash stay separate from discrete quarters.
6. Current and previous supported mapper versions remain readable while new captures are imported. Source/basis/currency partitions are not blended; later same-publication mapping evidence takes preference.

Financials now explains withheld profit/EPS inputs. The automatic source selector, financial-health calculations and gap inventory use the same saved official partition. Explicit provider selection remains available.

## Coverage inventory and remaining data limits

The dated inventory contains 2,727 instruments:

| Result | Instruments |
| --- | ---: |
| Official statements imported, target history still incomplete | 2,144 |
| No supported official statement partition | 240 |
| Confirmed ETFs; company statements not applicable | 343 |

No instrument is certified as meeting every configured five-year period/key-metric target in this checkpoint. A company can have several years of income data and still miss balance-sheet, cash-flow or profit inputs.

Current normalized review reasons are:

| Reason | Documents |
| --- | ---: |
| Exact symbol/current ISIN mismatch; historical identity needs evidence | 4,737 |
| No supported company totals remain after validation | 3,367 |
| BSE inline-XBRL format/scale requires separate transformation review | 1,015 |
| BSE source is not well-formed plain XML | 97 |
| Archived BSE issuer-search identity unavailable | 3 |
| Selected/current filing-period mismatch | 2 |

Raw source-stage holds are separate: NSE 973 identity-review, 145 data-review, 70 unavailable; BSE 68 data-review. The file-review export contains 19,029 **review records**, including partial-import exclusions and source-stage records. It is not a count of distinct missing stocks or distinct wholly rejected files.

Historical ISIN changes, split/bonus EPS adjustments, dated shares outstanding, ambiguous source periods and unsupported inline transformations are **not** automatically approved. Bank/NBFC accounting models and peer benchmarks remain subject to their existing readiness gates. No forced aliases, YTD subtraction, invented dates, or blanket “healthy” status were added.

## Downloadable outputs

On the normal Data Health page, **Official financial history · remaining gaps** shows dated counts and two CSV download links:

- `official-financial-coverage.csv`: all 2,727 inventory instruments, selected source/basis/currency, observed periods, missing target dates, missing key metrics and review reasons.
- `official-financial-review-files.csv`: 19,029 stage-labelled records with document key, official source URL and reason.

Both exports are generated atomically from saved stores. Spreadsheet formula-like text is escaped. The download API accepts only the two fixed export kinds; the same-origin bridge preserves attachment filenames. Viewing/downloading an audit neither fetches filings nor resets held records.

Regenerate after a material import using `backend/app/engines/data/jobs/audit_official_financial_coverage.py`, with the dated inventory and official ETF-list paths. It does not silently update the application instrument master or claim complete current-market universe coverage.

## Verification and recovery

- **88 focused tests passed**, including explicitly enabled local PostgreSQL integration checks. Two dependency deprecation warnings do not affect the result.
- Focused frontend lint passed. The actual desktop launcher completed its optimized production build and printed `JOVADO is ready`. A redundant independent build attempt was rejected by Next's concurrent-build lock; the successful launcher build was used for verification.
- Regular-app APIs returned official consolidated INR statements for both NSE INFY and BSE ADVIKCA. ADVIKCA September 2026 raw revenue INR 18,951,000, parent PAT INR −69,334,000 and diluted EPS INR −0.11 matched the stored values.
- The regular-app download bridge returned HTTP 200, attachment filenames and the expected 2,727/19,029 CSV row counts. Browser inspection confirmed the new gap panel and mapped-document totals.
- **34,854 archived original document records passed integrity checks again.** A new local ZIP backup includes original evidence, captures, CSV/JSON audits and consistent SQLite snapshots, including normalization.

Final verification record: `data/financials/financial-final-verification-2026-10-31.json`.

Backup: `data/financials/backups/financial-evidence-2026-10-31T004148.009491_0000.zip`, 860,893,313 bytes, SHA-256 `3e5acc550b6521462972801763ead4449648a30fadb7500c6e580621f0cd5bd1`, ZIP CRC verified. This is local file recovery evidence, not an off-device backup or PostgreSQL restore test.

## Source-format research

The archived BSE format audit found 442 plain XBRL roots, 1,018 well-formed XHTML roots and 97 XML parse failures. Some XHTML facts use a legacy `numdotdecimalin` name with the 2020 transformation namespace, so treating them as ordinary XML numbers would be unsafe without an explicit reviewed adapter. Registry function names and namespace versions matter; scaling of inline facts differs from the plain-instance `decimals` precision attribute.

References: [XBRL Transformation Registry 3](https://www.xbrl.org/Specification/inlineXBRL-transformationRegistry/REC-2015-02-26%2Berrata-2019-04-17/inlineXBRL-transformationRegistry-REC-2015-02-26%2Bcorrected-errata-2019-04-17.html), [Registry 4](https://www.xbrl.org/Specification/inlineXBRL-transformationRegistry/REC-2020-02-12/inlineXBRL-transformationRegistry-REC-2020-02-12.html).
