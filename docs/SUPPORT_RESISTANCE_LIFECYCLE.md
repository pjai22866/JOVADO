# Support/resistance lifecycle checkpoint

Updated 5 November 2026. Engine: `jovado-support-resistance-3.3.0`. Automatic validator: `jovado-level-validation-1.1.0`.

## Confirmed rules

1. Zone boundaries come from the confirmed source candles. When multiple sources merge into a new geometry/version, that version becomes known at the latest source confirmation. Breaks, reactions and recent zone-residence evidence cannot be replayed before that boundary existed.
2. A support becomes a potential resistance only after a confirmed close strictly below its lower boundary minus the configured ATR buffer. Resistance follows the reverse rule. A close outside the raw wick/body zone but inside the buffer cannot change the role.
3. The latest confirmed buffered break determines the role even if price returns inside the zone. A developing/live candle cannot reverse that confirmed history or reactivate a broken/pending/retired zone.
4. Every role flip, including a return to the original role, requires a completed opposite-side retest. Until then the zone is broken or role-flip-pending and is not selected as an active S/R reference. A retest can begin immediately on the candle after a confirmed break.
5. Reaction strength/wick classification waits for five subsequent confirmed candles, unless the reaction fails earlier on a confirmed close. An early departure is retained as a separate measurement; it does not backdate the eventual strength label. Incomplete observation windows do not count as completed holds.
6. Three confirmed buffered crossings retire the zone. A live probe cannot override retirement.

These are JOVADO's structural-zone rules, not a claim that original LuxAlgo produces the same zone or lifecycle. Source price/feed parity, SMC and trade-plan outcomes remain separate work.

## What changed

The previous implementation could infer current role directly from the last close's side of the raw zone, while break evidence required an ATR buffer. It could also replay merged geometry from the earliest source confirmation and resolve a reaction at its early departure while using a later observation window to classify strength. Those inconsistent timing/role paths have been corrected. Reaction windows now describe genuinely separate completed episodes.

Old arithmetic-only audit results (v1.0.0) are not promoted into lifecycle certification: the cards show checks pending until a current report is generated. Existing saved reports are not silently rewritten. New engine IDs distinguish revised calculations and can change active zones or setup readiness.

## Evidence

Frozen sample: TCS, RELIANCE, HDFCBANK, IRCON and INFY; Monthly, Weekly, Daily, 1H, 15m. No new market acquisition was necessary for this replay.

- 25 full timeframe cases; 1,062 zones: zero arithmetic/lineage/lifecycle-check errors.
- 50 truncated-history timeframe cases also independently audited.
- At 50% and 75% history prefixes, 697 unchanged-zone comparisons covered 1,153 break and 1,600 completed-reaction records. No earlier record differences. Comparisons exclude zone versions whose source membership/geometry changes; this is a bounded causality check, not exhaustive no-repainting proof.
- Regression coverage includes buffer-only closes, return inside zone after break, flip back to origin, live-probe protection, merged-source timing, incomplete strength windows, retirement and successful retests in both directions.

Reproduce without network or credentials:

```sh
PYTHONPATH=backend .venv/bin/python scripts/audit_level_lifecycle.py --input-dir /path/to/frozen-snapshots --output-dir /path/to/separate-results
```

Frozen inputs: `/Users/jaimin/Documents/Codex/LuxAlgo-research-sources-2026-11-04/multi-stock-level-audit-2026-11-05/`.
Replay results: `/Users/jaimin/Documents/Codex/LuxAlgo-research-sources-2026-11-04/lifecycle-replay-2026-11-05/`.

Backend suite: 388 passed; frontend focused checks: 11 passed. TypeScript check and an isolated production build passed. Preview on ports 8032/3012 verified engine 3.3.0, audit 1.1.0 and all five check summaries with zero audit errors on the fresh TCS response. Screenshot and response are saved with the replay evidence. Main-project production build subsequently passed after the agent-started stuck build PID 10961 was stopped through Activity Monitor. The build lock is gone and frontend/build/BUILD_ID exists. After the user ran the launcher, normal managed S/R, audit and version files matched source hashes. The normal app on port 3010 visibly showed audit 1.1-compatible results: TCS 1H and 15m Checks Passed; Monthly/Weekly/Daily Review Required. Expanded 1H evidence showed 45 zones / 80 source references and explicitly covered buffered breaks and retest timing. Main build and everyday-app activation verification are complete for this lifecycle correction. External indicator/feed parity, SMC and trade-plan validation remain pending. Screenshot: lifecycle-checks-daily-app.png in the replay evidence directory.
