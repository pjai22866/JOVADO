# F&O restriction closeout — 30 October 2026

## Implemented

One bounded official-source collector discovers the current ban file and previous completed-session combined-OI report through NSE's public daily-report catalog. The ban file's **effective trade date** is parsed independently of catalog publication/reference date. The MWPL percentage uses the combined report's **Future Equivalent Open Interest / MWPL**, never notional OI or one expiry's futures OI. A previous comparable official report supplies percentage-point movement when identity matches.

Checks run at API startup and at most every 15 minutes while JOVADO runs. Failed fetches retain dated evidence and expose errors; they do not turn a previous trade date into current clearance. A calendar gap, malformed file, absent report, corrupt original, inconsistent next-day restriction flag or unsupported schema remains unknown/partial. Explicit NIL is supported; an ambiguous header-only file is held for review. This conservative empty-file policy can require a source-format review if NSE publishes a different empty-list representation.

Original catalog/CSV/ZIP bytes are retained by SHA256, alongside revision history and atomic daily snapshots. Default archive: `~/Library/Application Support/JOVADO/data-archive/fno-restrictions`. `JOVADO_FNO_RESTRICTIONS_DIR` can override it; the isolated verification uses the workspace's `data/fno-restrictions`. Source checksums are checked when reading saved snapshots. No API keys, paid reports or PDFs are required.

The shared `/api/home/fno-restrictions` projection powers Home, F&O Workspace, Research's F&O tab and Data Health. All render the effective restriction date separately from quote and imported closing sessions. Current futures retain genuine price/OI data while known ban membership downgrades review priority to caution. Missing-symbol coverage stays UNKNOWN. Data Health includes the feed in reconciliation, so a missing restriction feed cannot silently pass all checks.

Workspace tabs: In ban, Near entry, Near exit, All reported stocks. Proximity bands are application choices (not banned and ≥90%; banned and ≤85%). Distances use the regulatory 95% entry / 80% exit reference. Crossing a proximity band does not change actual membership or predict a date of entry/exit.

## Actual official files verified

- [NSE daily-report catalog](https://www.nseindia.com/api/daily-reports?key=FO).
- [Ban effective 30 October](https://nsearchives.nseindia.com/archives/fo/sec_ban/fo_secban_30102026.csv): **KAYNES, SAIL**.
- [29 October combined OI/MWPL](https://nsearchives.nseindia.com/archives/nsccl/mwpl/combineoi_29102026.zip): 218 stocks; next-day no-fresh-position symbols exactly match the dated ban file.
- [28 October comparison](https://nsearchives.nseindia.com/archives/nsccl/mwpl/combineoi_28102026.zip): same-symbol/ISIN utilization comparison.

KAYNES: 92.8466% versus 95.6715%; remains in ban. SAIL: 84.9629% versus 85.0003%; appears in Near exit, still **in ban**. No non-banned stock matched the ≥90% near-entry band in this dated report. These observations are closing-report context, not intraday utilization.

## Validation and remaining rollout

Parser/projection tests cover trade-date versus reference-date distinction, explicit empty versus missing/malformed files, stale reports, holidays/weekends, zero/nonfinite values, FutEq versus notional numerator, official-list hysteresis, corrupt evidence, URL restrictions and current-priority downgrade without losing quotes or mutating caches. Existing F&O priority, live-freshness, option arithmetic and Data Health tests pass. Frontend production build and focused ESLint pass.

Browser checks on the isolated app confirmed two ban members, one near-exit row and 218 reported stocks. Near exit filters to SAIL with 84.96%, previous 85.00%, change −0.04pp and distance 4.96pp. Opening SAIL in Research displays exactly the same dates/values/status. Screenshot: `fno-ban-watch-2026-10-30.png`.

Final targeted suite: **99 passed**. Browser Home summary showed KAYNES and SAIL for the same effective date; Data Health showed both rows and exactly the same utilization/prior/change values. The live-futures preview contained 213 usable contracts at the final check; neither ban member had a usable current row then, so live production priority for those two stocks was not demonstrated by that snapshot. The deterministic live-priority test verifies downgrade without discarding a genuine quote. Ban status remains visible independently of quote availability.

The user relaunched the everyday JOVADO runtime and confirmed ready. **Installed-runtime verification passed on 30 October 2026.** Website port 3010 and restriction API on 8021 returned HTTP 200. The installed projection was READY for trade date 2026-10-30, reference 2026-10-29 and prior 2026-10-28, covering 218 stocks with KAYNES and SAIL in ban. Data Health's `fno_restrictions` reconciliation check was PASS. The actual installed Workspace near-exit filter returned SAIL at 84.96%, prior 85.00%, change −0.04pp and distance 4.96pp; its Research link opened the same dated restriction. Installed Home showed KAYNES and SAIL for the same date. Runtime screenshot: `fno-runtime-ban-verified-2026-10-30.png`.

Closeout: the agreed current F&O scope, including installed-runtime rollout, is verified. Additional capabilities listed below remain explicitly deferred rather than implicitly implemented. The verification is a dated observation; source failures and future calendar coverage continue to be reported by the implemented health gates.

Previously deferred scope remains deferred: official derivatives-universe entry/removal event tracking, scanner redesign/wiring, Telegram, user-defined technical logic, broader live stock chains, intraday archives, multi-expiry live comparisons and IV history. Missing option legs still suppress PCR/Max Pain; no values were fabricated to close data gaps. Financial-download workers were not changed.
