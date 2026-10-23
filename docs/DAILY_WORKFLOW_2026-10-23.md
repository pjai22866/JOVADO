# Daily workflow implementation — 23 October 2026

## Existing pages; no new navigation tab

- `/` is My Daily Desk instead of a redirect to RELIANCE. It reads existing
  prices, dated sector reports, GCD batch counts and saved watchlist observations.
  GCD batch counts are not labelled as next-week counts.
- `/alerts` includes Alert Control Center: installed/loaded scheduler, latest
  per-category delivery proof, next eligible check, routing, worker observations
  and explicit absence of proof. GET never sends a test or starts a scanner.
- `/data-health` shows the last full restore test separately from file availability.

## Research alignment

Research v2 uses the same sorted sector-membership rule as existing GCD/Stock
Profile. All candidates and the selection rule are disclosed. This is current
membership, not point-in-time historical membership. The existing rule may pick
a broad sector when a stock has multiple memberships; no new classification is
silently invented.

Nifty breadth requires exactly 50 members with positive raw closes at the same
two completed official sessions. 49/50 is unavailable, not full coverage. It is
completed-day/current-universe breadth, not intraday or historical-membership
replay. Corporate actions are not inferred from raw close changes.

Real RELIANCE verification returned HTTP 200 with Nifty, India VIX, official
NSE filings, sector benchmark and completed breadth available. Nifty Energy was
selected; Infrastructure and Oil & Gas were disclosed as additional memberships.

## Telegram additions

- **Daily Review:** after a verified daily refresh, one frozen dated digest
  compares the delivered morning baseline to today's official relative move.
  Missing baseline is explicit. New Daily Breakout/VCP (Daily) matches use
  previous COMPLETE runs, price >=INR20 and a 20-session average turnover >=INR1Cr.
  Six names per scanner plus the remaining count are shown, with current-date
  delivery/OBV where available. Full website results remain unchanged.
- The pipeline indexes those two already-computed native scanners into existing
  workspace run/membership tables without rerunning engines or copying prices.
  Completed sessions 21/22 October were indexed using successful pipeline records.
- **Watchlist setups:** active-session round-robin refresh, at most two stocks
  per five-minute pass. Eleven stocks take roughly six passes (~30 minutes plus
  provider latency), not a five-minute per-stock SLA. Mandatory missing/stale
  Daily data preserves prior observations. Initial baselines, missing-data states
  and price-level-only changes do not alert. Meaningful saved state/lane changes
  are personal-only, with observation, analysis and confirmed-candle times.
- **Official filings:** validated exact-symbol NSE announcements, personal-only.
  No headline-derived ex-dates, event ratios, sentiment or price forecasts. First
  activation establishes a baseline without an old-news flood. Batches check five
  stocks, retry missing sources after 15 minutes and keep coverage; evening
  observer passes continue the remaining symbols.
- **Private weekly portfolio review:** owner unlocks a portfolio and explicitly
  selects one enabled PERSONAL receiver. Consent persists after locking until
  disabled. Saturday summary uses recorded open positions, seven-calendar-day
  exit records and existing cost-basis/charges calculations, not live broker P&L.
  Group recipients are rejected at configuration and dispatch. Delivery is
  restricted to the exact consented recipient ID. No consent was enabled here.

## Scheduler reliability

On 23 October at 08:45 the old morning worker skipped because the folder lock
from the 22 October failure remained. Four workers now use PostgreSQL session
advisory locks released on disconnect. Old /tmp folders are unused, not deleted.

The observer can recover missed/partial morning delivery between 08:45 and
10:00 on verified NSE days, checking both parts for every eligible receiver
(or a complete dated status), using the same morning lock and existing event
keys. Recovery does not promise delivery before 09:00 if the host/data was late.
Worker results, schedule state and actual Telegram delivery remain distinct.

## Backup verification

22 October's archive successfully restored **3,717,978 daily price rows** into
a new disposable database. It was removed after verification. Master database
and original archive were preserved. SHA-256 proof is in the existing recovery
audit. The utility validates its generated name and never restores over jovado.

New backups validate the archive directory before promotion. Full restore is
separate: `zsh scripts/verify_database_restore.sh /absolute/path/to/backup.dump`.
A past test proves that tested SHA archive only, not future archives.

Off-device encrypted backup is NOT activated; destination and key custody need
user selection. Local recovery verification is not off-device protection.

## Activation and verification boundary

Source changes require the normal STOP/JOVADO launcher restart before installed
runtime activation. No Telegram test broadcast, portfolio opt-in, new navigation
tab, support/resistance alert or order execution was added during development.
Future scheduled sends must be verified from actual delivery records.
Tests/browser QA do not themselves prove scheduled delivery.
