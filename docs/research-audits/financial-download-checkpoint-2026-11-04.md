# Financials original downloads — 4 November 2026

The previously running collection completed on 31 October. Its 37,214 original-document records and backup hash were rechecked on resume. A fresh six-endpoint official NSE discovery on 4 November found **331 additional missing-period originals across 331 symbols**; all 331 downloaded successfully.

## Verified result

- **37,545 NSE/BSE original-document records** are archived, including review originals. These are document records, not distinct fiscal periods.
- Zero files are queued in the selected NSE/BSE collection. All original hashes/fact sidecars passed; no integrity failures.
- Saved formats include 35,708 NSE XML records, 198 necessary direct financial JSON alternatives, 11 official HTML alternatives, and 1,628 BSE originals.
- AXTEL's six BSE originals are saved with retained exact issuer discovery metadata.
- Thirteen focused recovery/identity/period/backup tests passed again on resume. The normal application bridge returned HTTP 200 and the same source counts.
- Per-instrument CSV covers 2,727 inventory rows. 351 exact or officially corroborated old ETF symbols are excluded from company-statement targets. Application instrument masters are not changed by this audit.

## Remaining source exceptions

Ten company inventory symbols have no original in the checked financial-result indexes: BONFIG, FUSIONCX, HDFIRE, MANIKA, MONEYVIEW, ORIENTCABL, PARASHLTH, SMT, TONBO, ZETWERK. These recently listed issuers need source availability follow-up; absence in these indexes is not a claim that the companies have never published financial information. Index targets without originals also include pre-listing, SME reporting cadence and unfiled periods; complete five-year metric history is not certified.

Two unavailable exchange XML URLs refer to a single J&KBANK period, 31 December 2021, in standalone/consolidated bases. Both exact official JSON requests returned no financial detail rows on 4 November. The issuer website has a 15-page report at https://www.jkb.bank.in/sites/default/files/2025-04/Financials_08022022_17022022.pdf; the web index describes both bases. The actual direct download returned HTTP 200/application-pdf but **1,467,484 null bytes and no PDF header**. It was rejected as a usable report. Request/response evidence and an explicit source-review reason are retained locally; no numerical values were imported from it.

There are 89 historical broken-URL records; all but those two have period-level original alternatives. A period alternative can use a separately archived reporting basis and does not approve combining bases. Remaining identity/schema/units/EPS review holds remain distinct from download completion.

## Local backup

`financial-evidence-2026-11-04T090510.361036_0000.zip`

- Size: 896,627,134 bytes
- SHA256: `733640b9f6438204b0418c2ebe52f6665364e05bda03a9c4530168661c931bd0`
- ZIP CRC verification passed. Includes original files and consistent SQLite snapshots; same-device backup, not a PostgreSQL restore test.

Primary local evidence: `data/financials/official-download-inventory.json`, `official-download-inventory.csv`, `official-unavailable-downloads.csv`, `official-collection-final-audit.json`, and `verification-2026-11-04/remaining-source-recheck.json` / `jkbank-pdf-response-validation.json`.

No recurring schedule, scanner run, Telegram message or numerical statement approval was added by this download recovery.
