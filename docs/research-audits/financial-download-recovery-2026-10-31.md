# Official Financials original-data recovery — 31 October 2026

## Scope

Finish identified missing original downloads, preserving historical evidence. This work does not approve financial statement mappings, issuer aliases, EPS/share comparability or mixed-basis calculations.

The original planner selected one preferred basis globally per issuer. Recovery instead selects a necessary missing-period source when that preferred basis is not available for the period, while preserving the original reporting basis in a separate archive. Already archived review originals are not downloaded again.

## Sources and recovery

- Six recent official NSE integrated/legacy index requests refreshed successfully. Previous index bytes and pointer snapshots remain preserved.
- Initial recovery selected 2,167 additional XML references across 479 issuer symbols. The immutable initial plan is saved under `data/financials/recovery-plans/`.
- Verified official symbol-change chains are download provenance only. A current NSE filing index can corroborate a new symbol when the security-master snapshot lags; historical calculation aliases remain unapproved. Conflicting, cyclic or future-effective changes are rejected.
- Explicit NSE financial-details HTML links recover unavailable XML originals without inventing replacement URLs.
- The official NSE page script `showFRPopup` documents `/api/corporates-financial-results-data`. Exact archived index fields supply its request parameters. Necessary historical JSON results are archived rather than downloading attachment ZIPs/PDFs. Missing response-period fields remain marked as unverified; a conflicting returned period is rejected.
- AXTEL's BSE transient source issue recovered all six listed originals, preserving exact BSE code/ISIN search evidence. Retry handling preserves discovery metadata and records per-document timeouts.
- Exact ETFs and officially corroborated old ETF symbols are excluded from company-financial targets. No application security master or scanner configuration changed.

## Verification and limits

Thirteen focused tests pass for missing-period selection, already-archived review files, alternate official links, rename safeguards, source bounds, response-period validation, BSE identity parsing, integrity checks and consistent backup snapshots.

The final one-shot stage rechecks original file hashes and fact sidecars, exports a per-instrument download inventory and unavailable-link register, and creates a verified local backup. That backup includes source-index snapshots and the official public script used to establish endpoint provenance. It remains a same-device backup, not an off-device or PostgreSQL restore test.

Download record counts are not distinct fiscal periods or certified complete statements. New listings can lack exchange result references; SME filing cadence and pre-listing periods must not be treated as failed quarterly downloads. The CSV explicitly separates periods with checked index references from targets without such references.

## Final run evidence

The 31 October worker and recovery stages finished with **37,214 original-document records**, zero queued files and zero integrity failures. The verified local backup is `financial-evidence-2026-10-31T012918.478629_0000.zip` (888,370,078 bytes; SHA256 `7b259553d1619cd2571adce5401ec477aadd6e94c30bee7be8a8656317243b60`). Its hash was rechecked successfully on 4 November. A fresh 4 November index refresh found 331 more required period originals, which also downloaded successfully; see the later checkpoint for current counts.
