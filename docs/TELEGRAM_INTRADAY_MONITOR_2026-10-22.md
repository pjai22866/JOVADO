# Telegram sector observer — 22 October 2026

## Implemented

- `/live` reads fresh Upstox sector/Nifty quotes and up to two liquid,
  directionally relevant constituent stocks per leading/weak sector. `/market`
  retains its completed-day research contract. Existing authenticated private
  and family-group reply rules remain unchanged.
- Five-minute worker; active NSE sessions only for rotation notifications.
  Observation starts 15 minutes after opening. A relative classification must
  persist across two consecutive, distinct five-minute buckets. Thresholds:
  leading at +0.35 percentage points vs Nifty, weak at -0.35; otherwise in line.
  General rotation messages have a minimum 15-minute cooldown, and unchanged
  classifications do not trigger repeat messages. These are research defaults,
  not buy/sell signals. Outperformance can still mean a negative absolute return.
- Morning follow-through references an actual SENT morning map, not an assumed
  plan. Its baseline is frozen in `telegram_monitor_state`. If morning delivery
  cannot be verified, that limitation appears in the message.
- Personal-only health changes require two observations and a 15-minute
  cooldown. Feed recovery is reported once. Daily refresh has grace until
  20:15 IST, after the ordinary 18:45 and 19:15 refresh attempts. Missing published
  delivery or short IPO history is not mislabelled as an outage.
- The existing private watchlist-change dispatcher is reused after 20:00 when
  that day's verified daily refresh completed. It already runs from the daily
  pipeline; delivery/state deduplication avoids duplicate user notifications.
- Existing market-pulse policy controls general personal/group delivery.
  Watchlist and health messages never use its group destination.
- New local LaunchAgent checks every 300 seconds. STOP unloads it. The worker
  never starts Docker or a scan. An advisory database lock prevents overlapping
  workers; queued event keys/text are persisted before delivery, and existing
  per-recipient delivery records handle retry deduplication.

## Data identity and freshness

The Upstox official NSE equity master refreshes shared `nse_symbols` keys once
per observed day. Failed downloads retry after 15 minutes, not every tick.
An incomplete master is rejected. Exact unmatched names are left unmapped;
old unmatched keys are cleared on successful full-master refresh. No guessed
ISINs or duplicate price store is introduced. On 22 October, 2,354 of 2,627
reference symbols matched the provider master; unmatched names are not fabricated.

Quote response equity keys are trading symbols; `instrument_token` supplies
the actual requested ISIN identity. Duplicate provider identities are rejected.
Quotes require provider timestamps, positive finite values, current IST day,
age at most 120 seconds, and sector/stock vs Nifty timestamp skew at most
60 seconds. Fetch time never substitutes for provider quote time.

Stock liquidity selection uses exactly 20 completed observations, average daily
turnover at least INR 1 crore and last completed price at least INR 20. Up to
eight liquid stocks per selected sector are checked, then two relevant names
are displayed. This is not a scan of every stock or a total market census.

Delivery, OBV and the liquidity reference remain completed-day information,
explicitly dated, not live institutional flow. Support/resistance is excluded.

## Verification and activation

The schema migration is `a7c9e1f3b567`. Tests cover freshness, quote identity,
observation gaps, cooldown, retry text, private health, closed sessions, mapping
failure, morning delivery prerequisites and command routing.

Real read-only verification at 15:00:48 IST on 22 October returned 17 sectors
and 12 constituent stock names; no Telegram test broadcast was sent.

Source implementation and local migration do **not** mean the installed runtime
has restarted. The normal JOVADO launcher copies the new source/worker and
installs the observer. Run STOP_JOVADO.command followed by JOVADO.command once.
Then `/live` verifies the installed command path. An actual scheduled send must
still be confirmed from delivery records; it is not inferred from unit tests.

The Mac must be awake, logged in, network-connected, Docker/database available,
and the Upstox login valid. A powered-off/sleeping Mac cannot send alerts. If the
database itself is unavailable, this worker cannot retrieve recipients or send
its own health alert; an external uptime monitor would be a separate feature.

Diagnostics: `/tmp/jovado-intraday-monitor.log` and
`/tmp/jovado-intraday-monitor-launchd.log`.
