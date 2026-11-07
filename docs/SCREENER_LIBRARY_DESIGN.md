# Technical screener — Library first

## Current decision (6 November 2026)

The initial library incorrectly grouped legacy scanner outputs. The user clarified that the new Screener must calculate indicator conditions across all available stocks, independently of Scanner Workspace. Index universes are optional narrowing filters, not the source of the all-stock list.

The user explicitly selected **SMA only; remove EMA/WMA from this screener**. Approved periods: **5, 10, 15, 20, 50, 65, 100, 200**. Exclude 25, 30 and 40. Keep the chosen Library first layout.

## Implemented step 1: daily SMA

- Read-only `/api/technical-screener/sma`; never reads legacy scanner memberships, writes scan records, executes old scanners or downloads provider data.
- All stocks uses the NSE symbol master, including entries outside every index list. This master currently also includes some exchange-traded fund securities; no new instrument-classification heuristic has been introduced. Index selection uses the canonical `india.indices` / `india.index_constituents` tables; unavailable/empty membership fails closed rather than falling back to all stocks.
- Conditions: current price above/below SMA; fresh price crossover above/below; price just above/below within a visible selectable percentage; shorter SMA crossing above/below a longer SMA. The last pair requires short period < long period.
- SMA is the arithmetic mean of the required daily closes. Crossovers compare both the prior close/SMA and latest close/SMA without rounding inputs. Prior equality is allowed; current equality is not a crossover.
- Near conditions require strictly above/below, with a selectable distance (0.25%, 0.5%, 1%, 2%, 3%, 5%; default 1%). This is an explicit JOVADO setting, not a claim of StockeZee's undisclosed tolerance.
- Only completed stored daily data; today's row is withheld before 16:00 IST. Show the actual data date; no live-data claim.
- A shared last-N market-session date window prevents stale, missing and invalid closes from matching. A crossover needs N+1 closes. Missing history is DATA_REQUIRED, with missing dates, distinct from NO_MATCH.
- Calculations use canonical `india.prices`; no additional split adjustment is applied. This is not a guarantee of exact TradingView or StockeZee agreement where price adjustment/source/settings differ.
- Results: compared close/short SMA, reference SMA, percentage distance, status; stock name/symbol search, pagination, CSV, Research and Trend links. Saved filters store the full SMA settings locally in the browser under a new key; obsolete scanner bookmarks are not relabelled as indicator filters.
- Existing Scan Hub and Scanner Workspace are preserved separately. No changes to scanner schedules, Telegram, S/R or trade execution.

## Verification

- 13 backend checks cover approved periods, exact 65-period mean, position vs crossover, prior-SMA comparison, no pre-comparison rounding, directional proximity, MA-to-MA crossovers, invalid inputs, missing dates and all-stocks/index scoping.
- TypeScript and isolated production build passed.
- Actual canonical data: 5 November 2026. 65 SMA / price above: 3,603 master entries; 2,449 evaluated; 880 matches; 1,154 need data. 603 matches are outside every current index list.
- Independent direct SQL average for TCS agrees: 65 SMA = 2298.246153846154.
- Nifty IT: 10 evaluated, 9 matches, no missing data for 65 SMA / price above.
- Longer-history check found the TCS 201-session window missing 1 February 2026. Long SMA/crossover coverage remains explicitly DATA_REQUIRED instead of silently skipping that session.
- Browser verified approved period choices, 53 index choices, all-stock matches, Nifty IT narrowing, Research/Trend links and saving/removing a filter. Responsive DOM checks: desktop width 1441 with page width 1441; mobile width 390 with page width 390. Browser screenshots saved, although the in-app browser full-page capture crops/stitches its fixed header imperfectly.
- Evidence: `/Users/jaimin/Documents/Codex/SMA-screener-verification-2026-11-06`.
- Daily managed runtime activation is **COMPLETE** after launcher refresh. Daily frontend/backend are healthy. Browser checks confirm approved SMA periods, 53 index choices, all-stock coverage (3,603 entries; 880 matches for price above 65 SMA), and Nifty IT narrowing (10 evaluated; 9 matches). Data date remains 5 November 2026. Daily screenshot: `sma-daily-app.png`.

## Next steps

1. OHLC: preserve all 14 reference conditions; obtain the two cards hidden by the reference's initial six-per-group view and verify precise definitions for trend/reversal/tick rules before enabling them. The OHLC card currently says Next module, without fabricated matches.
2. Continue the remaining approved technical families, each with explicit settings, data coverage and calculation checks.
3. Fundamental, valuation, growth and financial health remain the final phase.

Reference category: https://www.stockezee.com/stock-screener/technical/moving-averages/sma
OHLC reference: https://www.stockezee.com/stock-screener/technical/ohlc-patterns

## Reference-style card layout (6 November 2026, subsequent revision)

The user supplied screenshots and requested a StockeZee-style category sidebar, grouped condition cards, and a separate results view. This replaces the calculation-dropdown presentation without replacing the SMA engine.

- Sidebar contains SMA plus the remaining planned technical families. EMA/WMA stay excluded by the user's explicit choice. Unimplemented families are labelled Next/Later and do not display invented results.
- Named cards use the eight approved periods. Six price-versus-SMA groups have eight cards each; two separate SMA-to-SMA groups have all 28 ordered period pairs each: 104 named conditions total. This is a JOVADO expansion of approved settings, not a claim to duplicate the reference's preset count or undisclosed implementation.
- No Short SMA / Long SMA dropdowns. A two-average condition is explicitly named, e.g. `20 SMA Cross Above 100 SMA`. Single-average cards are named e.g. `Price Cross Above 10 SMA`.
- Library: search, group/profile filters, saved-only, per-card bookmarks and View all. Cards open their actual condition and preserve selected index scope; saved presets restore their full settings.
- Results: switch-condition strip, 10/25/50/100 rows, symbol/name search, all-stock/53 index universes, CSV, numeric sorting with missing values last, show/hide optional columns, pagination, Research/Trend and external TradingView links.
- Table now shows signal date, close, previous close, change and percentage change, and the relevant SMA(s). Previous session uses the same canonical date window as the indicator calculation. Missing previous close never becomes zero or a fabricated change. Prior comparison values and missing-data reasons are available in per-row details.
- Formula help is collapsed by default. Daily data is labelled EOD; no intraday trading-style recommendations were inferred from period length.

Research checked: Fidelity's SMA guide and TradingView's Moving Averages documentation confirm equal-weight arithmetic means and distinguish price crossovers from two-average crossovers. The SMA calculation itself is unchanged.

Validation: 14 backend checks, 3 new frontend checks, TypeScript and isolated production build passed. Browser verified card-to-condition mapping, named 20/100 crossover (8 matches), price/10-SMA crossover (326 matches), saved/removal, sorting, 53 index choices, Nifty IT narrowing (4 matches; 10 evaluated), and responsive widths (1441 desktop and 390 mobile, no page overflow). Source session: 5 November 2026.

Independent source-price check: NOIDATOLL's 10 SMA is 3.514 (display 3.51), close 3.85, previous close 3.41 and change 12.903226%. The user's EMA10 reference shows 3.52; these are different moving-average definitions and are not compared as identical calculations.

Evidence: `/Users/jaimin/Documents/Codex/SMA-card-layout-verification-2026-11-06`. This revision's daily-app activation is **COMPLETE** after launcher refresh. Daily frontend/backend health and database health passed. Browser shows the grouped SMA cards, the 10-SMA price-cross results table (326 matches), all 53 index choices, no Short/Long period dropdowns, and NOIDATOLL close/previous close/change/SMA values matching preview. Daily evidence: `daily-library.jpg`, `daily-results.jpg`.

Sources:
- https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/sma
- https://www.tradingview.com/support/solutions/43000502589-moving-averages/

## Hourly and Custom SMA

- The Daily catalog keeps 104 conditions. The 1H catalog has 50 conditions across 10, 20, 50, 100 and 200 SMA. Both use completed candle closes.
- 1H windows start at the NSE session open. Each window is exactly 60 minutes. The short end-of-session bar is excluded. A completed Upstox hourly bar takes precedence. A minute-derived bar requires all 60 confirmed minutes, and takes its close from the last minute.
- Custom uses the same date windows, symbols and crossover comparisons as the presets. The enabled base, extra-filter group and trigger must all pass. Within the extra-filter group, choose AND or OR. Saved custom filters are local to the browser.
- A 200 SMA crossover requires 201 consecutive confirmed hourly closes. To seed only the needed prior hourly history after reconnecting Upstox, run from the project root `PYTHONPATH=backend .venv/bin/python -m app.engines.data.jobs.upstox_backfill --sma-hours TCS RELIANCE INFY`. Supply mapped symbols to expand coverage. This job stores only missing hourly bars. The existing live collector supplies confirmed minutes for the current trading session.
- Stored-data verification for 6 November 2026 at 15:15 IST: All Stocks 20 SMA price-cross-above evaluated 29 of 3,605 stocks and returned 2 matches, GRANULES and MONEYVIEW. Direct checks of both stocks' source closes reproduced their crossovers. The remaining 3,576 lacked a complete window. Live market verification requires an active Upstox connection and an open NSE session.
- After reconnecting Upstox, seeded 100,500 confirmed hourly candles for 500 mapped symbols. At the same 6 November close, the 200 SMA price-cross-above scan evaluated 50 of 50 Nifty 50 members, 500 of 501 Nifty 500 entries, and 500 of 3,608 All Stocks entries. Nifty 500 had 11 matches. The unmapped Nifty 500 entry was DUMMYHEG.

### Automatic hourly maintenance

- The JOVADO live backend starts an hourly sync worker. It loads up to 300 confirmed candle slots for mapped equities, prioritises missing same-session bars and catches up gaps after a restart. The reader can also use complete stored minute buckets. Upstox must be connected and the local backend running. The broad universe fills in batches because Upstox serves candles per instrument and limits request volume.
- A PostgreSQL lease prevents this worker from competing with the initial bulk backfill. The initial loader writes each symbol independently. Subsequent runs can reuse confirmed bars already stored.
- The 8 November 2026 Muhurat session uses one common continuous cash window from 14:20 to 15:15 IST. Its 55 confirmed minutes form one separately labelled candle in the 1H series. Regular candles remain 60 minutes. Reference: https://nsearchives.nseindia.com/content/circulars/CMTR76941.pdf
- Live provider delivery during market hours must still be checked. An expected candle can be missing for instruments with no full confirmed data, limited trading, a new listing or no Upstox mapping.
