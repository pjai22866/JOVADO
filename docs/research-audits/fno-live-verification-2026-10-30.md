# F&O live verification — 30 October 2026

Verified the regular running JOVADO app during the open NSE session, approximately 10:20–10:29 IST. Website 3010 and API 8021 responded successfully. Upstox was connected, PostgreSQL health passed, and both current index chains were available. No application code, scanner run, Telegram send or order was made.

## Current stock futures

- Initial frozen snapshot: 216/218 contracts, 10:20:10 IST. Recalculated each row's price change, OI change and classification independently from the supplied same-contract previous completed-session baseline: zero mismatches.
- Reference session: 29 October 2026. Baseline expiry and instrument identity matched current contracts. Classification gates used the published 0.25% price and 2% OI materiality thresholds before display rounding.
- Second snapshot: 10:26:31 IST. Price or OI changed for 215 matching rows, proving that acquisition refreshed rather than merely changing a display timestamp.
- Final frozen snapshot: 217/218 contracts, 10:28:58 IST. Independent arithmetic/classification checks again found zero mismatches.
- Initially KAYNES and SAIL were excluded. A direct read-only Upstox probe found a fresh KAYNES last trade; the next app refresh included it. SAIL's last-trade time was 29 October 2026, 15:35:59 IST, so withholding SAIL as current data was correct. Its broker request succeeded, but the returned trade observation was old.

## Index chains and calculations

The first frozen live chains were independently summed and evaluated at every returned strike using OI-weighted intrinsic payouts. Ties used the lowest strike. PCR, total OI and Max Pain matched the app.

| Snapshot | Expiry | Paired strikes | PCR | Max Pain |
|---|---|---:|---:|---:|
| Nifty live, 10:20:06 IST | 3 Nov 2026 | 104/104 | 1.337 | 22,950 |
| BankNifty live, 10:20:06 IST | 23 Nov 2026 | 154/154 | 0.972 | 55,500 |
| Nifty closing, 29 Oct 2026 | 3 Nov 2026 | 104/104 | 1.441 | 22,900 |
| BankNifty closing, 29 Oct 2026 | 23 Nov 2026 | 154/154 | 0.970 | 55,500 |

Later live PCR values changed normally. At 10:26 IST Home displayed Nifty 1.325 / BankNifty 0.972, with the same expiries and Max Pain as the corresponding current API snapshot. The Workstation's separately observed 10:24 IST values were dated accordingly. Different acquisition times were not forced to match.

## Home, Workstation and Research agreement

- Queried the actual production Research snapshot endpoint for every one of Home's 218 imported closing futures. Compared session, expiry, previous session, price/OI changes and positioning: zero mismatches.
- Nifty and BankNifty closing option metrics matched Home versus actual Research responses, including exact snapshot IDs, expiry, PCR and Max Pain.
- The actual Workstation rendered current futures, current index option cards and separately dated imported Research detail. Home rendered current group counts and current index option cards. Both read the shared endpoints/calculations.
- RELIANCE's imported closing chain had 41 returned strikes but only 38 complete CE/PE pairs. Its unavailable PCR/Max Pain was expected under the completeness rule.
- No application-origin browser console errors were observed. Three unrelated Chrome-extension errors were excluded from that statement.

## Verification boundary

This completes the pending open-market check for the implemented source scope. Current feeds are REST/provider snapshots, not independently timestamped exchange OI ticks. Full listed-strike coverage is not independently proven. Stock Research detail is imported EOD; this check does not create live stock option-chain coverage, intraday historical archives or new indicators. No current snapshot is a promise about future feed availability.

[Machine-readable evidence](/Users/jaimin/Documents/Codex/2026-09-04/jovado/docs/research-audits/fno-live-verification-2026-10-30.json)

![Workstation current-session view](/Users/jaimin/Documents/Codex/2026-09-04/jovado/docs/research-audits/fno-live-workstation-2026-10-30.png)
