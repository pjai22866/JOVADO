# Financials mapping and validation — 4 November 2026

## Result

Imported **29,733 supported original-document records** using `nse-reported-xbrl-v5`, compared with 24,447 before this pass: **5,286 additional usable filings**. Every previously imported document remains represented in the new version (zero lost document keys). PostgreSQL contains exactly 29,733 v5 source captures. A repeated import processed zero records; there are no runtime/database import errors.

There is saved official statement history for **2,161 inventory symbols**. All remain PARTIAL against the full configured financial-history/metric target; this is not certification of complete Financials coverage. Another 215 inventory rows have no supported official statement partition, and 351 verified ETF/old ETF symbols are excluded from company-statement targets.

## Mapping changes

Legacy exchange files can contain two contexts with identical quarter dates even though their own explicit reporting-date facts say one is YTD. Previously the conflicting numeric values caused both contexts to be withheld. V5 withholds the internally contradictory context, preserves an independently valid quarter, and never invents YTD dates or subtracts periods. Plain-XML records originally marked DATA_REVIEW by the raw collector are now passed through the same strict identity/unit/date mapper; **85** additionally passed. A raw schema hold resolved by mapping is omitted from the unresolved-original export, while remaining context/metric holds are retained.

Example checked in the running app: 3MINDIA, quarter ended 31 December 2022, reports revenue **INR 9,930,341,000**, owner profit INR 1,248,069,000 and diluted EPS INR 110.79. The contradictory FourD/YTD context remains withheld. Amounts use reported INR units; `decimals=-5` is precision, not a crore/lakh multiplier. EPS corporate-action comparability remains false.

## Evidence and validation

- **42 focused tests passed**, including real PostgreSQL round trips, historical/revised periods, separated reporting bases, missing inputs, schema-hold revalidation, identity rejection and conflicting legacy context dates.
- In the running application's same-origin bridge, Financials and Financial Health both returned HTTP 200 and identical source/basis/currency for TCS, INFY, LT, HDFCBANK and 3MINDIA. The recovered 3MINDIA quarter value was asserted against the saved original. No claim of Home-wide or score/valuation model completion is made by these checks.
- The database was stopped initially. The existing JOVADO launcher started Docker/PostgreSQL and deployed the mapper; the launcher reached “JOVADO is ready”. No scanner or Telegram action ran.
- Source/basis/currency partitions remain separate. V4 remains readable alongside V5 during the version transition. Old originals/captures remain retained.

## Remaining review work

There are **7,812 original-document records not approved by the strict mapping pipeline**: 6,514 evaluated review holds plus 1,298 raw identity/supplemental-format originals outside its accepted candidates. Separately, **12,401 imported files contain usable independent values alongside withheld context or profit/EPS inputs**; these are partial imports, not fully cleared filings.

The evaluated holds include **5,260 identity-review records across 493 symbols**. The detailed export distinguishes missing archived identity, historical ISIN changes and differing filing symbols; no alias or historical security change was automatically approved. Remaining review includes BSE inline formats/transformations, malformed originals, unsupported company totals and two reporting-period conflicts. Direct JSON/HTML supplemental originals still need separately validated format adapters.

Financial calculations, EPS/share-action comparability, peer valuation benchmarks and Home-wide agreement remain later module work. Download/source exceptions from the previous checkpoint remain explicit.

## Local evidence

- `data/financials/financial-mapping-validation-checkpoint-2026-11-04.json`
- `official-financial-coverage.csv` and `official-financial-review-files.csv`
- `official-financial-identity-review.csv` / `.json`
- `financial-mapping-live-verification-2026-11-04.json`
- `financial-mapping-database-backups-2026-11-04.json`

Before/after custom-format PostgreSQL backups cover financial_source_captures, financial_statement_versions and financial_report_documents. SHA256 and pg_restore catalog reads are verified; full restore was not executed. Local original/capture evidence backup is recorded in official-collection-final-audit.json. Backups remain on this device.

Final evidence ZIP: `financial-evidence-2026-11-04T094244.998163_0000.zip`; 969,774,377 bytes; SHA256 `235dcc8a9076b020b462dc45821a9dd396e7df3184f8e595f2519493d76496db`; ZIP CRC passed. Final live app normalization count agrees at 29,733 imported records, with no import errors.
