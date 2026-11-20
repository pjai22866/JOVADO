# TradON

TradON, formerly JOVADO, is the standalone, India-first successor to the private trading dashboard. This directory is a one-way working copy of the latest supplied Quantora source; the Quantora source and the legacy Streamlit project remain independent and untouched.

## Current state

This is a **safe standalone copy with a live, read-only Chart Intelligence vertical slice implemented**, not a production-ready release.

- Quantora's working Research, Scan, Indices, charting, scanner and Trend Analyzer code is preserved as the functional starting point.
- The browser and API display TradON. Existing JOVADO package, storage, launcher and database identifiers remain in use.
- No live environment file, credential, token, database, log, dependency directory, build cache or Git metadata was copied.
- A provider-neutral, immutable M/W/D/1H/15m input/report contract and deterministic trend/structure foundation now exist behind `/api/v1/chart-intelligence`.
- The Chart Intelligence screen searches NSE equities, fetches Upstox closed candles, calculates M/W/D/1H/15m criteria, charts the result, and exposes a conservative trade-map gate.
- Daily-derived Weekly candles now become confirmed at Friday's 15:30 IST close and remain the reference throughout the following week; Monthly candles become confirmed after the final regular weekday close. In-progress periods remain excluded from signals. Every timeframe card and selected chart shows its exact confirmed-through date.
- NSE search suggestions merge the local PostgreSQL catalogue with Upstox's instrument master, including when a new database is healthy but has not yet been populated. Focusing the current symbol or typing a different symbol reopens live suggestions.
- The versioned JOVADO level engine is now `jovado-levels-2.0.0`. It separates the current test, nearest tactical level and next distinct major structure; detects range, trend, breakout and price-discovery modes; exposes every M/W/D/1H/15m multi-window level; and keeps ATR planning projections explicitly separate from historical resistance.
- The five timeframe cards now open and scroll directly to their selected chart. The professional chart includes EMA 20/50/200, an automatic regression trend line, a dedicated RSI 14 pane with JOVADO's 60/40 bands, a separate volume pane, shaded decision-zone boxes and persistent Trendline, Horizontal Line, Rectangle and Fibonacci drawing tools. Every automatic layer can be toggled independently from one compact indicator rail, while Plain and All provide one-click presets; manual drawings remain available in Plain mode. Moving the cursor across any candle updates a fixed Date/Time, Open, High, Low, Close and Volume readout without covering the selected candle. Technical readings stay directly below the chart and auditable criteria follow them.
- Chart colors use dedicated semantic tokens instead of sharing the general success/error palette: EMA 20 cyan, EMA 50 violet, EMA 200 amber, RSI magenta, Support emerald, Resistance coral, and differentiated low-opacity volume bars.
- The copied Trend Analyzer and Smart Engine calculations are shown side by side. The Smart score is explicitly marked partial while delivery, benchmark/sector RS, F&O context, and seasonality inputs are unavailable.
- Read-only RELIANCE provider/UI verification succeeded through the 2026-09-04 15:30 IST close. No database migration, account endpoint, or order endpoint was used.
- The project is backed up in the private GitHub repository `pjai22866/JOVADO`; the legacy source remains independent and untouched.
- Quantora-tagged engine-version strings remain intact intentionally. They identify inherited calculation behavior and must change only with reviewed parity fixtures.

For normal local use, follow the [Docker quick start](docs/DOCKER_QUICK_START.md). The `JOVADO.command` and `STOP_JOVADO.command` files in the project root provide a double-click macOS launcher, and the `jovado` shell command is configured for one-word startup. The old `START_JOVADO.command` name remains as a compatibility shortcut. The launcher keeps PostgreSQL in Docker but runs the local frontend and backend directly, so it does not require Docker Compose file-sharing access to this project folder. Keep `http://localhost:3010` bookmarked and refresh that same page after source changes. For a future chat or developer continuing this exact project, read the [project handoff](docs/JOVADO_PROJECT_HANDOFF.md) first. For deeper implementation context, start with the [functional inventory](docs/LEGACY_FUNCTIONAL_INVENTORY.md), [migration plan](docs/MIGRATION_PLAN.md), [Chart Intelligence blueprint](docs/CHART_INTELLIGENCE_BLUEPRINT.md), [Quantora level audit and JOVADO v1 design](docs/QUANTORA_LEVELS_AUDIT_AND_JOVADO_V1.md), [Phase 1 milestone](docs/PHASE_1_CHART_INTELLIGENCE.md), and [Upstox setup](docs/UPSTOX_CHART_INTELLIGENCE_SETUP.md). [Migration state](docs/MIGRATION_STATE.md) retains source provenance and safety evidence.

## Reserved local identities

These values isolate this copy from the original Quantora development defaults and the earlier JOVADO foundation:

- Web: `http://localhost:3010`
- API: `http://localhost:8021`
- Upstox login return listener: `http://localhost:8020` (used only for the registered OAuth callback; the main JOVADO API stays on 8021)
- PostgreSQL host port: `5440`
- PostgreSQL container/volume/database identity: `jovado_*` / `jovado`

They remain isolated local defaults. The included database password is a development placeholder, not a production secret.

## Safety boundary

Do not connect this copy to the live legacy SQLite database or run database migrations without a separately approved reconciliation. Upstox access is backend-only and read-only; tokens must move behind encrypted storage before deployment. Chart Intelligence must keep returning `WAIT` whenever mandatory confirmation inputs are missing. No order placement is implemented.

## Verified commands

From this project root:

- Backend: `.venv/bin/python -m pytest -p no:cacheprovider backend/tests`
- Frontend: run `npm run lint`, `npx tsc --noEmit`, and `npx next build --webpack` inside `frontend/`
- Recommended local startup: `jovado` (or double-click `JOVADO.command`)
