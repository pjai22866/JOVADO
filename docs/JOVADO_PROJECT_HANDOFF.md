# JOVADO project handoff

**Last reviewed:** 23-10-2026 (Asia/Kolkata)
**Project root:** `/Users/jaimin/Documents/Codex/2026-09-04/jovado`  
**Git remote:** private `pjai22866/JOVADO` repository

This is the durable project memory. A future chat should read it before
proposing or changing anything. It records user-approved intent, operating
boundaries, built work, and the safest remaining order. It deliberately
contains no credentials, tokens, account values, or private market data.

## Current status superseding older milestone notes

Read `docs/DAILY_WORKFLOW_2026-10-23.md` and
`docs/TELEGRAM_INTRADAY_MONITOR_2026-10-22.md` first. Telegram GCD, Seasonality,
Market Pulse, private watchlist and sector rotation are implemented; automatic
sector delivery to personal/group was verified on 22 October. Older milestone
wording below about Telegram not being active is historical, not current policy.
New 23 October source features still require normal runtime restart and actual
delivery verification. Portfolio sharing requires explicit unlocked-owner opt-in.
The proposed new tab is not specified; do not invent it. Support/resistance
Telegram work remains excluded.

## Product purpose

JOVADO is a private India-first market-research application for one user. It
helps inspect market/sector strength, delivery and F&O context, stock research,
scans, GCD season/cycle evidence, and charts. It is decision support, not an
automatic trading or order-placement system.

The legacy Streamlit dashboard remains a separate historical reference. Its
downloaded local data is valuable and is JOVADO's trusted raw-data source. Do
not overwrite, move, or silently create a replacement `nse.db` for it.

## Permanent user rules

1. Use clear Gujarati for user-facing replies and maintain a non-technical,
   easy interface.
2. Display every date as **DD-MM-YYYY**. API/database ISO dates stay internal.
   Shared client formatting is `frontend/src/lib/date-format.ts`.
3. Stock search inputs should automatically show matching suggestions while
   typing.
4. Do not make broad changes outside the requested tab/workflow. The user
   explicitly warned against changing unrelated Scan features during GCD work.
5. Keep honest data semantics. Never invent values to fill gaps; show a
   freshness state, `Unavailable`, or an honest empty state.
6. Telegram comes last, after dashboard stability and explicit approval. No
   live Telegram delivery is active.
7. Keep historical GCD evidence, seasonality, technical context and future
   alerting clearly separate from an automatic trade call.
8. Prefer one-click desktop launch/stop over terminal commands. Run only
   necessary background work to keep Mac heat and battery use low.
9. Explain/mock up material UI changes before implementation when the user
   asks for design approval.
10. The Watchlist redesign is deferred until main tabs are settled.

## Current user-facing areas

### Research / Trend

- Stock research and Trend Analyzer use provider-backed price/chart context.
- Chart Intelligence supports M/W/D/1H/15m, RSI(14), standard 40/60 bands,
  volume, levels, and saved/manual annotations where supported.
- Charts must show confirmed data dates; no partial candle is to be presented
  as confirmed history.

### Indices

- The Indices workflow includes sector leadership/reporting, sector-to-stock
  review, and All-Index RSI-GFS radar.
- RSI-GFS is an independent setup finder: qualifying stocks can appear even
  when their index/sector is not a top performer.
- Keep the core index/sector workflow first. GFS/additional radar content
  remains later in the page so it does not hide the core concept.

### Heatmaps

`/heatmaps` is the separate visual desk. Its four separate views are:

1. Market Heatmap
2. Sector Strength
3. F&O Positioning
4. Delivery Flow

The user can drill from a sector into stocks, then open a stock chart.
Volume/liquidity remain separate confirmations from delivery. Heatmaps must
use confirmed data and expose availability/freshness honestly.

### Scan / GCD

`/scan` contains Scan Hub, GCD Cycles, Scanner Workspace, Pattern Alerts, and
Accumulation Signals. GCD has two sub-views:

- **Cycle Explorer:** historical cycle evidence for one symbol.
- **Cycle Radar:** universe-wide active/near-term historical windows, so the
  user does not inspect every stock one by one.

GCD reading order:

1. Historical cycle quality: sample years, win rate, return, adverse move.
2. Calendar/month and near-term window.
3. Independent seasonality confirmation.
4. Technical/current-price confirmation.
5. Open the chart before a manual decision.

Approved GCD requirements:

- Sort high-quality/high-win-rate cycles first; low-evidence cycles later.
- Offer month-wise and bullish/bearish filtering.
- Offer seasonal, technical, or both-aligned confirmation filters.
- Show latest confirmed close and an in-place chart for radar results when
  data exists.
- Historical chart must use the clicked year/window, with context candles
  before entry and after exit, and distinct entry/exit prices.
- RSI(14) 40/60 bands must have visible distinct colors. Daily/Weekly/1H is
  offered only where data is actually available.
- Low/high break flags are stress evidence, not rigid automatic invalidation.
  A volatility breach can recover; show the historical outcome.
- Seasonal alignment is independent confirmation, not a hidden cycle-score
  addition.

### Shared navigation

A shared Back-to-top control exists in the application shell. It should take
the active page to its own starting filters without manual long scrolling.

## Data and refresh architecture

### Source boundary

- Legacy source owner:
  `/Users/jaimin/Downloads/JAIMIN PYTHON/scanner and delivery data`
- JOVADO does not create a competing empty legacy database. It refreshes the
  trusted source, then syncs/derives PostgreSQL data.
- PostgreSQL is JOVADO's app read model and must stay consistent with refresh
  audit records.

### Automatic jobs

- Daily after-market refresh: recovery-window source fetch, import, and
  analytical recomputation.
- Weekly, monthly, and F&O-candle jobs are separate schedules, not permanent
  busy loops.
- Launch catch-up runs only when the latest completed market session is
  missing. It can be CPU-intensive while recalculating real scans, but is
  bounded work rather than a continuous service.
- F&O candles refresh independently after the regular session using canonical
  15m/1h data.

### Recent reliability repair

The daily refresh records the exact active JOVADO child PID privately.
`STOP_JOVADO.command` can stop that one refresh alongside JOVADO services,
without killing unrelated Python/Node work. A stop request also prevents a
cancelled source stage from proceeding to costly analysis.

Pattern Alerts now supplies delivery shock, delivery percentile and volume
ratio to the candle-similarity feature builder. This fixes the former repeated
per-symbol refresh error caused by an obsolete function call.

## Local runbook

### Normal use

1. Double-click the JOVADO desktop shortcut or `JOVADO.command`.
2. It opens JOVADO at `http://localhost:3010` and starts required local
   services.
3. Use **Stop JOVADO** after the session. It stops JOVADO web/API/callback,
   any active JOVADO refresh, and JOVADO PostgreSQL while preserving data.

The launcher uses an optimized Next production server instead of an always
watching development server. Its setup-monitor background loop is disabled by
default, and the status badge does not globally poll every minute. These
choices specifically reduce heat and battery use.

| Service | Address / identity |
| --- | --- |
| Web | `http://localhost:3010` |
| Main API | `http://localhost:8021` |
| Upstox OAuth callback | `http://localhost:8020` |
| PostgreSQL host port | `5440` |
| PostgreSQL container | `jovado_postgres` |

Do not revive old Docker frontend/backend containers for normal use; current
JOVADO runs web/API locally and only PostgreSQL in Docker.

### Heat/battery diagnostic baseline

Earlier overheating had three distinct contributors: an independent old
Streamlit process on port 8501, a catch-up refresh doing real full-market
calculations, and an earlier Next development-server/monitor behavior. The
old Streamlit process was stopped, and production/bounded-refresh controls
were added. If heat returns, identify an active JOVADO refresh first. Never
kill unrelated apps or system services without user approval.

## Git and backup status

- Work on `main`; remote `origin` is
  `https://github.com/pjai22866/JOVADO.git`.
- Before edits, run `git status --short -b`; preserve unrelated user changes.
- Commit coherent work with clear messages and push after authorized changes.
  A failed push caused by internet/DNS does not lose a local commit; report it
  accurately and retry only after connectivity returns.
- At handoff creation, `7db3be5 Make daily refresh stoppable and fix pattern
  alerts` was ahead of GitHub because `github.com` DNS could not be resolved.

## Verification expectations

Use tests in proportion to the changed surface. Typical checks:

```text
zsh -n JOVADO.command
zsh -n STOP_JOVADO.command
zsh -n scripts/run_daily_market_refresh.sh

cd backend
/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python -m pytest tests/test_candle_similarity_participation.py -q

cd frontend
npm run build
```

Frontend production build has passed. `npm run lint` currently has
pre-existing React set-state-in-effect errors in `AllIndexGfsRadar.tsx`,
`MarketReports.tsx`, `SectorStockActionDesk.tsx`, and `GcdCycleRadar.tsx`.
Do not claim lint is clean unless those are fixed and re-run.

## Remaining work priority

1. Stabilize daily use: startup/stop, freshness, error handling, and honest
   availability states.
2. Improve GCD only additively with real data: Radar review flow, current
   chart/context, clear evidence and seasonality confirmation. Do not change
   unrelated Scan workflows.
3. Improve Heatmap/Research usability only where data supports it.
4. Design the deferred dedicated Watchlist after main tabs are approved. It
   should record why/where a stock was added (GCD, Scan, Heatmap, manual).
5. Wire Telegram last, after final alert-rule and secret-handling approval.

## Safe start for a new chat

Open a new chat in this repository and say:

> Read `docs/JOVADO_PROJECT_HANDOFF.md`, inspect current Git status, and
> continue only my requested task. Keep DD-MM-YYYY dates and do not change
> unrelated tabs.

The new agent must then read this handoff, run `git status --short -b` in the
**2026-09-04** project root (not an older sibling folder), verify the requested
behavior before editing, test changes, commit them, and report GitHub push
status separately from local commit status.

## Safety boundaries

- No order placement, automated trade execution, or credential display.
- No fabricated market values for missing provider/local data.
- No destructive database reset, Git reset, or legacy-data overwrite without
  explicit approval.
- Never commit access tokens, API keys, database data, logs, or personal
  financial data.
