# Index data alignment — 22 October 2026

## Implemented and verified against the local database

- Migration `c3e5a7b9d123` applied.
- All 52 supported official index histories refreshed through 21 October 2026.
- Active history: 12,688 verified completed closes, starting 27 October 2025.
- Preserved 13,100 original mixed-source records in `india.index_history_quarantine` before replacement/cleanup. Invalid calendar dates and incomplete-session rows are excluded from active history; originals are recoverable.
- Official close writes require source and verification time. A database trigger blocks the previous runtime's unverified quote writes from overwriting official closes.
- Live/delayed quotes now use `india.index_quote_latest`, never the historical daily-close table.
- Official stock lists fetched for all 52 indices. Changed lists were archived in `india.index_membership_archive` before replacement. This proves a match to the downloaded official CSV, not that an undated CSV cannot itself be stale.
- Daily pipeline refreshes membership before recomputing participation. Unavailable sources leave the existing membership intact.
- Fixed the participation query's reserved SQL alias and bounded prices by the requested completed session. Stale stock prices are not current coverage.
- Recomputed all 52 participation snapshots: 28 COMPLETE, 24 PARTIAL. Every one of the 17 sector indices has current price and delivery coverage for all downloaded constituents. Nifty Metal remains PARTIAL because current-month historical seasonality covers 14/15 stocks.
- Live Upstox samples for Nifty 50, Bank, PSU Bank, Metal and Energy were fresh and shared provider timestamp 22 October 2026 11:55:16 IST. This is a point-in-time check, not a promise of perpetual feed availability.

## Freshness rules in source

- Preserve the provider quote timestamp separately from download time.
- Unknown timestamps, delayed Yahoo quotes and quotes older than 120 seconds are not confirmed live.
- Live Nifty/sector comparisons require the same source and provider times within 60 seconds.
- Quote cache reduced from fifteen minutes to thirty seconds.
- Breadth, delivery and OBV evidence remain completed-day stock data with a separate date; they are not intraday institutional activity.
- Official index comparisons in GCD and Telegram exclude unverified sources.

## Remaining limitations — do not mark as complete

- Missing-current-price symbols in the downloaded membership universe: BAGMANE, BIRET, DUMMYHEG, DUMMYINGL1, DUMMYINGL2, DUMMYINXGN, EMBASSY, HDFC and IBULHSGFIN. Some are placeholders/other instrument types or stale official membership entries. Do not fabricate prices, delivery or rename histories. Keep coverage PARTIAL pending verified instrument/source mapping.
- Newly listed constituents may lack completed same-month seasonality; do not manufacture years of history.
- Intraday constituent breadth and intraday Telegram opportunity alerts are not enabled by this change. Delivery remains an after-market data source.
- The running backend uses a separate protected runtime directory. Permission to update it was not granted in this session. Relaunch through the existing `JOVADO.command` to activate source changes; database repairs are already applied. Do not claim the running API uses new source before relaunch verification.
- No Telegram test broadcasts were sent. No Git commit/push performed for this work yet.

## Verification

Backend test suite: 536 passed (two upstream deprecation warnings).
