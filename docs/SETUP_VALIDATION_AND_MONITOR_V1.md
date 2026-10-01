# JOVADO Setup Validation and Live Monitor v1

Date: 2026-09-21

## Step 1 — validation cases

Validation is a review layer over the same canonical Research v2 report. It does not change an
engine verdict and it does not produce a score. The initial review set should cover:

- an HTF support pullback with a confirmed 1H sweep/reclaim and 15m retest;
- a breakout followed by a valid retest;
- a range-bound stock where range rotation is the only appropriate family;
- a reversal candidate after an extreme liquidity event;
- a no-trade case with missing confirmation or poor reward-to-risk.

For each symbol, review Daily, 1H and 15m together and record whether the displayed state, level,
direction, pending confirmation, Entry, stop and target agree with the chart. A setup is considered
validated only when its state transition is explainable from confirmed candles and its dependency
report IDs remain unchanged for the same snapshot.

## Step 2 — persistent live setup monitor

`POST /api/v1/research-v2/symbol-monitor` reacquires the symbol through the existing provider-backed
Research v2 boundary, builds the multi-strategy registry, and compares it with the last persisted
observation for that symbol.

The monitor stores one latest observation in `india.setup_monitor_states` and appends only genuine
initial/state/setup transitions to `india.setup_monitor_events`. Repeating a poll for the same
setup fingerprint produces `NO_CHANGE` and no duplicate event. State is restored after a restart.

The monitor exposes:

- current preferred family, timeframe, direction and state;
- all three lane states and the next required confirmation;
- transition kind and previous/current state;
- `alert_eligible=true` only when a changed preferred candidate reaches `ENTRY_READY`;
- `trade_authorization=false` permanently.

The Technical Analyzer refreshes this monitor every 60 seconds while a stock is open. A genuine
transition refreshes the full report so the chart and setup cards remain in sync. The UI labels
state in text as well as color and announces transitions politely; it never places an order.

Telegram, scanner-wide polling and paper-alert delivery remain later phases after these validation
cases are reviewed against real market examples.
# Timeframe history update — 21 September 2026

Daily, 1H and 15m changes are stored independently inside each immutable event payload.
Each change stores the previous/current lane, family, direction, state, released price
levels, headline, next confirmation, last confirmed candle reference and detection time.
Detection time is not claimed as the exact market transition time. Baselines are marked
INITIALIZED, not historical entry signals. Legacy events remain readable but cannot be
retrospectively expanded into missing lane histories.

Semantic comparison ignores candidate/report IDs, which change with snapshots. Levels
and evidence changes are distinguished from status changes. Per-symbol transaction locks
serialize writes, and older analyses cannot overwrite newer observations.

GET `/api/v1/research-v2/setup-history?symbol=RELIANCE&limit=50&offset=0` reads saved
history without calling a market provider. The UI filters Daily/1H/15m within the latest
100 events, showing IST timestamps and previous/current levels. Older records remain in
PostgreSQL and are available through offset pagination.

The API lifespan starts a background worker for previously monitored symbols. It waits
60 seconds between cycles and one second between symbols; this is not a guaranteed
60-second per-symbol SLA. A database lease prevents overlapping worker cycles across
processes. Set `JOVADO_SETUP_MONITOR_ENABLED=0` to disable background checks. Provider
errors leave the last successful state intact; the UI shows its last successful timestamp.
The server, database, network and valid provider credentials must remain available.
Shutdown/sleep gaps are not backfilled. Historical replay, paper trades and Telegram
delivery are separate follow-up work.

Verification: 288 research-domain tests passed, including 7 monitor tests. PostgreSQL
rollback-isolated checks verified baseline insertion, duplicate suppression, isolated
1H changes, timestamps and pagination. A real RELIANCE observation and a subsequent
background refresh succeeded using the local runtime credentials on temporary port 8022.
The existing port 8020 process could not be terminated from the sandbox; the user must
restart the standard launcher to activate the new API there. No token was logged.
