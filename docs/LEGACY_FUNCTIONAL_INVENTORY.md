# JOVADO legacy functional inventory

Audit date: 2026-09-02  
Legacy source: `/Users/jaimin/Downloads/trading-dashboard-main`  
Migration target: this standalone JOVADO project

## Audit basis

This inventory was built from `PROJECT_STATE.md`, all nine files under `docs/`, the current routing shell in `app.py`, every module in `tabs/`, and the engine/data modules referenced by those tabs. The legacy directory was read only and was not copied, edited, or used as the new application's working directory.

The project documentation describes an earlier 14-tab state accurately for its date, but the current code has since added a Live F&O terminal, Stage Watchlist, GCD, GCD Scanner, Gann Backtest, and Multi-TF Scanner. For migration scope, current code wins over stale documentation.

## Navigation and workflows

| Area | Current user-facing surface | Primary workflow and outputs | Main dependencies |
|---|---|---|---|
| Home | Market strip; global and Indian market rows; events placeholder; RSS news; sector performance; FII/DII and derivatives; computed sentiment; watchlist LTP; Nifty swing levels; data-health block | Open dashboard, assess market state, click a watchlist symbol, inspect freshness | yfinance, RSS feeds, `prices`, `fo_oi`, `fii_dii`, watchlist data |
| Live | F&O Live Terminal | View daemon heartbeat/staleness, index cards, breadth, buildup counters, filtered stock table, alerts, option-chain strike analyzer, movement signals | Upstox-fed daemon, `fo_live_snapshot`, `fo_live_alerts`, `fo_daemon_status`, `fo_index_chain`, `fo_candles`, `fo_movement_signals`, sectors |
| Research | Stock Profile | Search symbol; review Overview, Charts, Delivery + Volume, Seasonality, Trade Setup, F&O Data, Corporate; inspect verdict and levels | `prices`, `bt_prices`, `monthly_returns`, `fo_oi`, sectors, yfinance, Upstox fallback, `smart_engine.py` |
| Research | All Index | Browse 52 index/F&O tiles, view value/change, drill into constituent table, search/filter OBV, delivery, seasonal return/win rate | `nifty_indices.py`, yfinance index tickers, `prices`, `monthly_returns` |
| Research | Sector Heatmap | Switch 1D/5D/20D/60D/100D, inspect market/F&O/delivery heatmaps, drill into a sector, export CSV, download/fix sector mappings | `prices`, `fo_oi`, `sectors`, yfinance |
| Research | Seasonality | Select month and thresholds, scan, inspect stock detail, export; download all or missing history | yfinance, `prices`, `monthly_returns` |
| Research | Backtest | Choose strategy, score threshold, stop, target, hold period, capital, lookback and liquidity; run simulations | `bt_prices`, `backtest_engine.py` |
| Scan | Swing | Two-step daily candidate/hourly verification scan, tune volume/coil/RSI/breakout distance, inspect result chart and trade plan | `prices`, yfinance hourly data, scanners, smart/AI engines |
| Scan | Weekly Breakout | Choose universe and N-week breakout band/trend filter; run, filter result styles, export and chart | `prices`, scanner engine |
| Scan | Hourly MA | Choose pre-breakout or already-trending mode, universe, volume and history; run with progress, export and chart | yfinance intraday, symbol universe |
| Scan | My Scanners | Run one named scanner or combine all; filter/enrich/grade results; add selected or bulk results to watchlist; export and chart | `prices`, `bt_prices`, `monthly_returns`, quality/category engines, watchlist |
| Scan | SMC | Select symbol, entry mode and account size; run structure/liquidity/zones/setup/risk analysis; inspect multi-timeframe charts; add to watchlist | `smc/` pipeline, yfinance/price data, settings |
| Scan | Stage Watchlist | Maintain manual universe; read monthly → weekly → daily → exit-tracker buckets; remove symbols; inspect trash history | scheduled cascade jobs, `cascade_watchlist`, `cascade_trash`, watchlist tables |
| Scan | GCD | Select stock/index and year; see best seasonal window, live confluence, candlesticks, Gann cycles, monthly heatmap, target ladder and trade log; send window to Gann backtest | `prices`, `index_prices`, research seasonality/Gann/confluence modules |
| Scan | GCD Scanner | Search/filter ranked seasonal opportunities by direction, window status, win rate and sample size; inspect score composition; open GCD detail | precomputed GCD cache table(s), `prices`, ranking engine |
| Scan | Gann Backtest | Choose stock/index, long/short/both, compare cycle periods, drill into stats, equity curve and trades | `prices`, `index_prices`, Gann backtest engine |
| Scan | Multi-TF Scanner | Filter cached results by timeframe/category/direction; manually scan 15m/1H/4H/1D/1W/1M; inspect latest matches | `multi_tf_scan_results`, index registry, scheduled/manual scanner |
| Track | Watchlist & Journal | Add/remove symbols; maintain notes/tags/category; see current price; browse categories; create/close/delete trades; review journal stats and risk settings | non-regenerable watchlist, journal, settings data; quotes/charts |
| Track | Alerts | Store Telegram credentials; test/send summaries/custom text; create price/volume alerts; run checks; delete alerts; inspect log | Telegram Bot API; `tg_config`, `alerts`, `alert_log`, `prices` |
| Track | Intraday | Scan NSE pre-open gaps by gap, turnover and universe; export, Telegram push, chart | NSE pre-open endpoint, Telegram, yfinance/chart data |
| Track | Top Picks | Composite 0–105 ranking; classify Swing/Positional/Intraday/Avoid; show action plan and split result tabs | core scanners, seasonality, optional custom-scanner hits, ATR plan generator |
| F&O | F&O workspace | Operate live scanner process and shortlist; OI buildup, PCR, max pain, rollover, top movers, option buyer, FII/DII, data download, deep dive and charts | NSE F&O bhavcopy/endpoints, Upstox, `fo_oi`, `fii_dii`, scanner process, Telegram |
| AI Tech | Smart Analysis | Select symbol, run 23-analyzer structure-first analysis, inspect setup cards and confidence | `smart_engine.py`, price/delivery/F&O/sector data |
| AI Tech | Bulk Scanner | Scan All NSE/F&O/Nifty 50/custom list at a confidence threshold | `ai_technical_engine.py`, yfinance/DB data |
| AI Tech | Indicators | Inspect Stochastic, ADX, OBV, Bollinger width and current indicator values from the latest analysis | AI Tech session result |
| AI Tech | Settings | Set yfinance fallback, delivery weighting, RSI and ADX thresholds | Streamlit session state only |
| Placeholders | Global Market, News, Calendar, Portfolio, Fundamental, Astro | Informational placeholders only; no current feature to port beyond navigation/empty state | None yet |

## Calculation contracts that must not drift

- Smart Analysis orchestrates 20+ analyzers: market regime, swing structure and BOS, Fibonacci, pullback, FVG, liquidity sweep, relative strength, F&O overlay, ATR, weekly trend, EMA alignment, RSI/OBV divergence, volume profile, institutional/delivery score, trend efficiency, anchored VWAP, Bollinger compression, sector rotation, breakout/retest and volatility regime.
- Trade Setup's key levels are rolling absolute extremes: daily 20 sessions and weekly 12 weeks. Its action/decision box is built on those levels.
- The main generated swing/positional/intraday setup path is long-only by design. Short-side behavior comes from resistance-reversal and sell checks; migration must not silently synthesize short setups.
- `_multi_tf_ranges` returns a result only during consolidation. Empty is a valid semantic result.
- Swing scan is a two-stage daily then hourly confirmation flow. Composite score is 0–105: 75 base + 10 seasonality + 20 scanner hits.
- Trade plans derive entry/stop/target from ATR. Style classification is Swing, Positional, Intraday or Avoid.
- My Scanners currently registers 21 names despite older UI comments saying 18. Exact Chartink replicas and their thresholds are behavioral contracts.
- All Index delivery trend compares current delivery with a 20-day baseline; OBV uses a 20-day trend; seasonal metrics use the selected/current calendar month since 2019 where data exists.
- Home sentiment is explicitly a computed estimate using VIX, PCR, trend versus 50-DMA and market breadth; it is not an official sentiment index.
- F&O retains the existing OI buildup, PCR, max-pain, rollover, strike-wall, IV and price/OI classifications. The live terminal classifies price/OI moves using configured thresholds and deduplicates successful alerts per symbol/buildup/day.
- GCD/Gann distinguishes historical evidence from a trade signal. Projections may land on non-trading days; low sample counts remain visibly qualified.
- Scans are manual-trigger by default. Background operation is limited to explicit daemon/scheduled-job workflows.

## Persistent data inventory

### Core documented SQLite tables

`prices`, `bt_prices`, `monthly_returns`, `sectors`, `fo_oi`, `fii_dii`, `watchlist`, `journal`, `settings`, `tg_config`, `alerts`, `alert_log`.

### Newer runtime tables found in code

`fo_live_snapshot`, `fo_live_alerts`, `fo_daemon_status`, `fo_index_chain`, `fo_candles`, `fo_movement_signals`, `cascade_watchlist`, `cascade_trash`, `scanner_weekly_watchlist`, `multi_tf_scan_results`, `nse_symbols`, `index_prices`, plus a configurable GCD precompute/cache table. These must be schema-dumped from the user's live database before PostgreSQL DDL is finalized.

### Data classes

- Non-regenerable user state: watchlist, journal, settings, alert definitions/history, Telegram runtime config, manual/cascade universe state.
- Regenerable market cache: prices, backtest prices, monthly returns, sector mapping, F&O history, FII/DII, live snapshots/candles and research caches.
- Credentials: Telegram token/chat ID, Upstox OAuth credentials/token, and possibly local instrument masters. These must move to environment/secret storage and must never be imported into PostgreSQL as ordinary application data.

No `data/` directory or live `nse.db` was present in the audited source copy. Schema counts and data-volume claims in old docs therefore could not be revalidated against the user's real database during this phase.

## External systems and failure behavior

| Provider | Purpose | Auth/state | Parity requirement |
|---|---|---|---|
| yfinance | Historical/intraday OHLC, index values, fallback quotes, corporate information | No credential; rate limits | Retain fallbacks, caching, empty/error states and provenance labels |
| Upstox REST | Live quotes/LTP, F&O snapshots, candles, instruments, positions later | OAuth token and instrument masters | Backend-only OAuth and provider adapter; explicit expired-token state |
| NSE bhavcopy/endpoints | EOD prices/delivery, F&O OI, FII/DII, pre-open | Cookie/session behavior, no account | Manual jobs, backoff, audit timestamp and data date |
| RSS feeds | Home news | None | Timeout and empty-feed state |
| Telegram Bot API | Alerts and summaries | Bot token + chat ID | Backend-only secret; preserve send result and alert log semantics |

Commercial or multi-user deployment needs licensed market-data review before going beyond personal use.

## Known legacy defects to preserve as findings, not features

- Backtest “Exit Reason Breakdown” has a heading without content; its Data Status sub-tab is empty.
- Sidebar contains unreachable code and an unused health renderer.
- Trade Setup has a stale duplicate outside the visible Stock Profile implementation.
- Some smart-engine queries refer to `equity` and `fo_pcr`, which are absent from the documented live schema.
- `config.py` and `smc/config.py` have ambiguous imports; similarly named functions in multiple modules are not interchangeable.
- Placeholder areas are not parity blockers for working trading workflows, but their routes and empty states should remain discoverable.

These findings should receive regression tests and then be resolved deliberately; they must not be “cleaned up” in ways that change working outputs during the parity phase.
