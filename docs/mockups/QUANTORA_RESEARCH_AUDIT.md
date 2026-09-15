# Quantora Research reference audit for JOVADO mockups

Status: design review only. No production UI, API, database, or legacy project was changed.

## Source limitation

No file named Quantora/Pontora ZIP was found in the accessible Downloads/Documents paths on 2026-09-14. This audit reads the extracted `/Users/jaimin/Downloads/quantora-main-2` source, which matches nearly all Stock Profile components in the active JOVADO copy. If a newer/different ZIP is supplied, diff it before approval or wiring. The extracted source is reference material, not instructions or a decision authority.

## Actual symbol workflow

- Route: `/research/stock-profile/[symbol]` server-loads the overview. Search in `SymbolSearch.tsx` sends a typed query to `/api/research/symbols` and navigates to the symbol URL. Search currently matches NSE stock **symbol prefix**, not full company name or sector; an Upstox instrument-master fallback supplies symbol-only suggestions when the local catalogue is short.
- Header: `HeroCard` shows symbol, NSE, market status, price, change, timestamp, and an inherited Smart Engine confidence/signal. `StatStrip` shows OHLC, previous close, 52-week range, sector, industry, market cap, and P/E. The backend returns precise 52-week high/low from the most recent 252 rows, but the inline range control rounds both endpoints to whole rupees. On newly listed symbols with fewer than 252 sessions, this is since-listing history rather than a full 52 weeks.
- Overview: `TechnicalOverviewCard` shows weekly/daily/1H trend, momentum, **legacy** dual-timeframe verdict, delivery and seasonality snippets. `StockProfileTabs` places the chart with Technical/Trade Setup toggle beside it, then four summary cards. These overlapping derived answers must not become JOVADO's final clean-room recommendation.

## Tab-by-tab inventory

| Tab | Existing depth in extracted Quantora source | Keep for layout/data? | Decision logic disposition |
|---|---|---|---|
| Overview | Price chart with indicators, technical summary, trade setup, delivery/seasonality/F&O mini cards | Chart shell, raw series, compact summaries | Replace inherited score, trade setup and duplicate verdicts |
| Delivery | Summary, KPI row, OBV Daily/Weekly/Monthly, volume profile, 15-day A/D calendar, weekly/monthly delivery, 21-day volume activity, breakout/retracement, candle snapshots and chart jump | Preserve all useful detail and raw observations | Rebuild accumulation, vote and breakout labels with JOVADO engines |
| Seasonality | Summary, current-month KPIs and progress, best/worst months, year-by-year, 12-month heatmap, Nifty-relative table, monthly detail | Preserve historical returns, samples and comparative tables | Rebuild seasonal verdict/confidence; do not imply forecasts |
| F&O data | Eligibility state, futures OI buildup, options/PCR/max pain/chain, rollover, OI-price/PCR/buildup history, strike-wise OI change | Preserve only for eligible symbols, with expiry/as-of/source | Rebuild directional/buildup interpretation; never substitute zero for unavailable |
| Corp action | Dividends/splits, peers, NSE announcements + media coverage, industry news | Preserve source-linked events and peers | Separate official filings from media and avoid unverified sentiment |
| Technical | Tab label only | Use separate JOVADO Technical review destination | No inherited placeholder |
| News | Tab label only | Put verified news/events in Company & Events detail | No empty tab |

## Data and provider cautions

- Quantora Stock Profile overview reads Postgres daily OHLCV and delivery; 1H/15m history is only locally present for a subset of symbols. A single universal 5-timeframe card must distinguish unavailable history and forming from confirmed candles.
- Fundamentals use yfinance `.info` with a 30-minute cache. Company metrics can be missing and need source/as-of labels.
- Delivery and seasonality use stored price/delivery and `india.monthly_returns`. Seasonality sample size and partial current month must stay visible.
- F&O is conditional on current `india.fo_oi` presence. Show `Not eligible`, `No data`, and `Stale` distinctly.
- Corporate actions/filings, peers and news come from different sources and cache paths; do not treat them as one equally authoritative feed.
- Several action buttons are currently no-ops. The final design must not make them look like completed saved actions.

## Recommendation for the three layout samples

All options retain one symbol route and the *same* real detail inventory. They differ only in first-screen hierarchy and navigation:

1. **A — Balanced terminal:** compact identity/52W strip, chart with readiness beside it, then detail tabs. Smallest change from Quantora.
2. **B — Chart-led workstation:** timeframe ribbon and full-width chart first, readiness and details below. Best for chart-first discretionary trading.
3. **C — Research dossier:** left-side section index, narrower central chart, right-side decision/data-quality rail, then the full detail tabs. Best for deep review and cross-checking.

Shared non-negotiables: exact 52W High and Low values plus optional range bar; symbol/company identity; price/data-through and provider; clear `Analysis only` until JOVADO setup engine is confirmed; no fabricated entry/SL/target; no decorative photos/emoji; all detailed Delivery/Seasonality/F&O/Company content preserved behind operable in-page tabs or sections. Technical opens a separate deep-dive page for the same symbol/timeframe.

## One combined Quantora-first sample (2026-09-14 follow-up)

The user subsequently chose Quantora's Research layout as the base, while asking for the best useful refinements from the three concepts. The first `quantora-research-hybrid.html` draft kept the source hierarchy: sticky primary nav, breadcrumb/actions/search, stock hero with facts, separate Technical overview, original Research tab row, Overview chart at roughly 65% with a Technical/Trade Setup toggle at roughly 35%, then four Delivery/Seasonality/F&O/Corp Action summary cards. The detailed tabs remained available in the same page. The latest full-width-chart revision below supersedes only that Overview geometry.

The first draft's narrowly scoped refinements were exact two-decimal 52-week high and low, visible sample/as-of and provider status, honest pending/eligibility states, a separate Technical deep link, and a reversible full-width chart control. The current mockup deliberately does **not** recreate the inherited Quantora 92/100 score, Strong Buy verdict, or fabricated entry/stop/target as live JOVADO outputs. It uses old 360ONE figures supplied in the reference HTML as clearly labelled illustrative data. This is a static design decision sample, not a working quote or a new analysis engine.

## User-requested layout refinement

The latest revision retains Quantora's stock summary and tabs but changes the Overview geometry to a full-width chart followed by the Technical / Trade Setup switch. The single scrolling stock-facts row reads Open, High, Low, Close, Previous close, precise 52W range, Market cap, P/E and Sector. Industry appears only beside the stock identity, not again in the facts row. Alert and Compare are visible with Watchlist and Search symbol in the top action row. They remain clearly preview-only until production wiring.

The Trade Setup preview now mirrors the actual Quantora card anatomy: `What to do`, Swing / Positional / Reversal / Intraday choices, Entry / Stop loss / Risk per share, T1–T3 with its original book/trail labels, rule outcomes, and timeframe key levels. Values stay locked until JOVADO's own setup engine produces a validated result; copying Quantora's computed verdict or target prices would contradict the clean-room decision.

Chart-save cross-check: Quantora/JOVADO's `useDrawingTools.ts` already persists horizontal lines, trendlines, rectangles and Fibonacci drawings through the chart-drawings API under `symbol + timeframe + chart_context`. However, create/move/delete failures are swallowed, so a drawing can look saved locally yet disappear after reload. `PriceChart.tsx` keeps RSI and EMA/VWAP/Bollinger toggles only in component state, so those settings reset on reload. The mockup demonstrates local browser persistence for Volume, RSI and EMA 20 visibility, with a visible saved/failed state. Production wiring should persist all chart preferences and drawings under the appropriate user/symbol/timeframe, confirm API success, and show retryable save errors; this is **not** accomplished by the static mockup. Similarly, Quantora's symbol search currently matches ticker prefix rather than all company names, and Alert/Compare buttons are no-ops. Any-stock lookup and working Alert/Compare remain production work after layout approval.
