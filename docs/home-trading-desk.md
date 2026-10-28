# Home trading desk — 27 October 2026

Implemented additions:
- Bounded frontend request timeouts; next poll retries failed requests. Global green markers age locally after five minutes. Daily sparkline history explicitly labelled.
- Nifty 50 / Bank Nifty actual observed quote charts and day ranges. Per-sector 5/15-minute movement requires an actual reference within 60 seconds of the requested interval. In-memory history resets on restart/session change.
- Liquid movers: gainers/losers, ≥2% opening gaps, within 0.5% of day high/low, VWAP and vs-Nifty context. Minimum ₹1 Cr last-price × cumulative-volume proxy, not execution liquidity or exact exchange turnover.
- Unusual volume ≥2×: at least five complete stored minute sessions, latest 20 within 45 calendar days; historical cumulative volume through current minute. Current quote must be in the same minute; up to 60-second conservative alignment offset. Only top 300 liquidity candidates checked. Missing history stays unavailable. Query bounded to 1.5s and optional: cannot break current quote acquisition.
- Options: nearest listed Nifty/Bank Nifty expiry, aggregate OI/PCR, provider prev-OI changes, ATM CE/PE IV, expandable strike prices/Greeks/bid-ask. Background 60s acquisition; 90s cache expiry. Retrieval time is not OI tick timestamp. No direction inferred from PCR alone.
- RBI RSS plus NSE meetings/results, ex-dates and recent announcements. Watchlist entries ranked first; 20 events per expansion. Date-only notices never invent a release time. RBI's timezone-less RSS dates are explicitly interpreted as Indian local time in response metadata.
- Watchlist current price, daily change, VWAP, relative Nifty performance alongside separately dated stored research. Existing overview returns first 20 saved symbols.
- Recent sector relative-strength crossovers and observed watchlist VWAP crossings. Comparisons require same-session snapshots no more than 90 seconds apart; highlights expire after five minutes.

Validation/data:
- Existing official Upstox historical importer populated 37,500 minute candles for ten pilot liquid stocks over 12–26 October. This is not all-market minute-history coverage.
- Verified official options responses for both indices; NSE events and RBI RSS accessible.
- No Telegram sends, order placement or scanner runs caused by these additions.

Remaining verification/coverage:
- Market-hours continuous UI verification remains necessary; this work was completed after NSE close.
- No new tick-streaming integration: India acquisition remains 15s REST snapshots with 5s UI polling; global provider delays remain.
- Full-universe minute-history backfill/ongoing replenishment not scheduled by this change. Volume coverage depends on existing intraday ingestion.
- Weighted index contribution and support/resistance model are not introduced.
- News is official-source coverage, not a complete geopolitical or consensus/surprise wire.
- Runtime copy requires normal JOVADO restart to apply repository source changes.

## Closing review — 28 October 2026

- India panels switch explicitly to `CLOSING` only when the live endpoint reports NSE closed. The live eligibility guards remain unchanged during the open session.
- Closing breadth/mood, indices, sectors, heatmap, liquid movers, watchlist and futures positioning read canonical completed-session stores, with their dates visible. A lagging cash date shows “Latest closing update pending”. The expected date uses actual NSE calendar closing time, including weekends/holidays.
- Sector/Nifty and stock/Nifty comparisons require the same current and previous dates. Missing stock closes are excluded from breadth; old index closes keep their own dates and cannot confirm closing mood.
- Closing movers use stored daily OHLC and full-day volume. Closing unusual volume uses at least five prior positive-volume daily observations, up to the latest 20 within 45 calendar days. This baseline is distinct from intraday same-minute volume.
- Closing market charts display actual stored daily history with dates; no intraday or 5/15-minute movement is derived from EOD candles.
- Official NSE index-option OI and closing option prices are available as a dated historical chain with explicit paired-strike coverage; PCR is withheld if a returned strike lacks a call or put leg. IV, Greeks and bid/ask are not invented from EOD files.
- Global futures, cash markets, commodities, currencies and news retain their independent refresh loop and observation timestamps. An NSE close does not stop external acquisition or re-label delayed feeds as live. Fresh external context can appear alongside an Indian closing review.

Closing verification (28 October, before NSE open):
- Actual PG result: 27 October cash, 3,358 comparable stocks of 3,441; 2,288 advances / 1,001 declines / 69 unchanged. All 52 index closes dated 27 October; 17 aligned sector indices. 3,347 stocks had eligible daily volume history.
- Official NSE 27 October FO file imported: 41,200 records, 213 stock-futures symbols. Saved audit archive in `/Users/jaimin/Documents/Codex/JOVADO-data-archive/nse-fo/`; SHA256 `c086dbd47763ef7399dcb1b8dedb5c2396a04f36949fded8f42e641f0919d316`.
- Closing F&O groups: 1 long buildup, 112 short covering, 62 long unwinding, 37 mixed, 1 no material change. Nifty/Bank Nifty closing option chains: 144/161 paired strikes respectively.
- Chrome verified closing mood, breadth, heatmaps, option summaries, closing ticker and Auto members (15/15); independent global futures quotes advanced while India remained in closing mode.
- India VIX is absent from the canonical official index history. The current Upstox connection did not verify quotes, leaving broker-fed global cash/MCX fields unavailable. These gaps remain explicit.
- Validation: 751 backend tests, 34 selected Home frontend tests, production build and targeted lint passed. Temporary preview services stopped after verification; PostgreSQL left running.
