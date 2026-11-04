# Financials — deferred work and restart checklist

Updated: 4 November 2026. Jaimin requested that completed Financials work be committed to GitHub and the remaining work be kept for the final project pass. Do not silently treat this checkpoint as a complete Financials module or resume its deferred work during an unrelated module task.

## Completed checkpoint

- Archived 37,545 NSE/BSE original-document records; the selected download queue is empty. Original checksums and the local evidence ZIP passed validation.
- Imported supported facts from 29,733 original-document records with `nse-reported-xbrl-v5`, up from 24,447: 5,286 additional usable filings. Every previously imported document key remains represented. Re-running the import processed zero records.
- Preserved independently valid quarters while withholding legacy contexts whose own reporting dates/basis contradict their XBRL dates. Revalidated schema-held originals through the same strict mapper; 85 additionally passed.
- Kept source, currency, accounting-standard family, reporting basis, annual/discrete-quarter/YTD periods, original units and provenance separate. Historical EPS/share comparability is not automatically approved.
- Saved official statement history for 2,161 inventory symbols. Full configured history/metric coverage remains PARTIAL for all of them. Another 215 inventory rows have no supported official statement partition; 351 ETF/old ETF symbols are excluded from company-statement targets.
- Added Financials/Data Health source selection, YTD display, incomplete-input notices, downloadable coverage/review inventories and shared Financials/Financial Health source selection.
- Verified the running app for TCS, INFY, LT, HDFCBANK and 3MINDIA: Financials and Financial Health agree on source/basis/currency. The recovered 3MINDIA December 2022 quarter agrees with its saved original.
- Fixed the existing Desktop launcher and verified normal startup. Before/after financial-table PostgreSQL dumps and original/capture evidence backups remain local.

## Deferred work — perform in this order

1. **Historical issuer/security identity.** Resolve 5,260 evaluated identity-review records across 493 symbols using official historical ISIN, symbol-change and corporate-action evidence. Also review the 1,089 raw identity-held originals outside the mapper's accepted input set. An old ticker, same company name or apparent stock split is a candidate for investigation, not automatic approval. Retain the exact old/new ISIN and effective-date evidence; distinguish splits/bonus/renames from mergers/demergers and other changes in comparability.
2. **Additional formats and schema holds.** Implement separately tested adapters for BSE inline XBRL and its explicit transformations/scale (1,049 evaluated holds), direct NSE financial JSON (198 originals) and official financial-details HTML (11 originals). Review 102 malformed BSE originals, 101 unsupported company-total filings and two reporting-period conflicts. Preserve original bytes. Do not repair missing units, periods, context identity or namespaces by guessing.
3. **Incomplete inputs and full history.** Review the 12,401 partially imported files with withheld contexts or profit/EPS inputs. These already contain useful accepted values; they are not fully cleared filings. Rebuild the five-completed-annual-period/20-quarter coverage inventory, distinguishing missing key metrics, pre-listing periods, SME reporting cadence and results not yet available. Do not fill gaps from another source/basis/currency.
4. **Calculations and comparability.** Verify revenue/PAT/EPS growth, CAGR, TTM windows, ROE/ROCE, margins, cash conversion, debt and other ratios against source facts. Approve split/bonus EPS and share-count comparability only with evidence. Match price observation dates, share counts and financial periods for valuation. Check industry peers, loss-making/zero-denominator cases, percentile inputs, weights and missing-input rules. Keep bank/NBFC models distinct. Published score methodology must describe the implemented formula and visible inputs; provisional JOVADO checks are not a claim to reproduce StockeZee scores.
5. **Shared consumers and UI.** Complete Home/Research/Financials/Financial Health/any financial Workstation read-across for the same selected source, basis, periods and observation window. The five-stock Financials/Health checks above do not certify Home-wide agreement. Verify source switching, YTD/quarter distinctions, unavailable/withheld values, units/tooltips and exported inventories in the actual app.
6. **Final acceptance and recovery.** Re-run appropriate unit and real-PostgreSQL checks, source-to-app samples and financial-formula reconciliations. Confirm idempotency and preserve older revisions. Perform a full restore rehearsal and an off-device backup plan if durable disaster recovery is required; existing local dumps have verified catalogs/hashes but have not undergone a full restore. Update this checklist and commit/push the completed final pass.

## Outstanding source availability

- Ten recently listed symbols currently have no original in the checked financial-result indexes: BONFIG, FUSIONCX, HDFIRE, MANIKA, MONEYVIEW, ORIENTCABL, PARASHLTH, SMT, TONBO and ZETWERK. Recheck official sources later. This is not a claim that no financial information exists anywhere for those issuers.
- J&KBANK, 31 December 2021: two exchange XML links return 404 and exact NSE JSON requests returned no financial rows. The issuer has a report link, but the direct response received on 4 November was 1,467,484 null bytes with no PDF header. It was rejected. Retry only when the official source provides a usable document; preserve the existing failure evidence.
- There are 89 broken exchange URL records; 87 have period-level original alternatives. An alternative period reference does not approve combining different reporting bases.

## Counts and evidence needed when resuming

There are **7,812 unique original-document records not approved by the strict mapping pipeline**: 6,514 evaluated review holds plus 1,298 raw identity/supplemental-format originals outside its accepted candidates. The 12,401 partial imports are a separate, overlapping review concept. Review CSV row counts include multiple stages/partial inputs and must not be presented as distinct missing files or companies.

Tracked explanations:

- [Mapping and validation checkpoint](research-audits/financial-mapping-validation-2026-11-04.md)
- [Download checkpoint](research-audits/financial-download-checkpoint-2026-11-04.md)
- [Earlier coverage checkpoint](research-audits/financial-coverage-checkpoint-2026-10-31.md)

Local evidence under `data/financials/`:

- `financial-mapping-validation-checkpoint-2026-11-04.json`
- `official-financial-coverage.csv`, `official-financial-review-files.csv`
- `official-financial-identity-review.csv` / `.json`
- `financial-mapping-live-verification-2026-11-04.json`
- `financial-mapping-database-backups-2026-11-04.json`
- `official-download-inventory.json`, `official-download-inventory.csv`, `official-unavailable-downloads.csv`
- `official-collection-final-audit.json`, `official-normalization-status.json`
- `verification-2026-11-04/remaining-source-recheck.json`, `jkbank-pdf-response-validation.json`

The source ledgers, downloaded originals, PostgreSQL dumps, backups and `.env` files are local/ignored artifacts. A GitHub source-code commit does not upload them. Preserve them when changing machines or restoring the app.

## Safe restart

Start the maintained JOVADO launcher and verify the intended local database/archive root before importing. Read this checklist, the current ledgers and their dated evidence before choosing the next batch. Keep original identity/format holds until their specific reason is resolved. A changed mapper needs versioned provenance and meaningful regression checks; schema-held inputs may only be reconsidered through the same strict validation. No scanner wiring or Telegram work is part of this deferred Financials pass.
