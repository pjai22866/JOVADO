# Twin Pulse Home: data ownership and wiring plan

Status: Twin Pulse source implementation and source-runtime QA, 2026-10-24.
Initial DB refusal was resolved after Docker became available. See dated audit
below; original findings are preserved as history, not current blockers.
No provider purchases or external subscriptions were performed.

## Reuse existing canonical stores

- Cash OHLCV/delivery: india.prices, verified NSE EOD import; legacy fallback
  remains separately validated. Never overwrite EOD with live quotes.
- Official index history: india.index_value_history and existing official
  history refresh. Constituent-derived averages are not official indices.
- Membership: india.index_constituents. Current schema has no index weights
  or effective-dated membership. Do not claim weighted contribution from it.
- F&O EOD: india.fo_oi; expiry-specific comparisons. Existing intraday
  fo_candles must not be assumed to represent complete live futures coverage.
- Institutional cash: india.fii_dii stores gross buy/sell/net; current refresh
  imports from legacy fetch/sync. Verify coverage and official provenance
  before publishing trends. Preserve cash vs derivatives and provisional vs
  confirmed/depository scope distinctions.
- Seasonality/GCD/Delivery/OBV: reuse canonical existing computations and runs.
  Audit the appropriate existing public contract before choosing the shared
  adapter; do not create a second independent calculation for Home.

## Provider plan

1. India stock/index quotes: existing Upstox connection and instrument keys.
   Batch server-side; align provider timestamps and previous-close basis.
2. Live F&O: Upstox full quote supports OI but current shared wrapper discards
   it. Add contract-aware price/OI acquisition and prior-session baseline
   validation; neutral, stale/missing and rollover are separate states.
3. MCX INR gold/silver: verify actual MCX instrument access in Upstox first.
   Quote unit, expiry, instrument ID and source time are mandatory. Do not
   substitute global-price currency conversion for an MCX or retail quote.
4. Global: investigate Upstox Global Instruments first. Official docs now
   list global instruments for quote/history APIs. Verify cash/futures type,
   delay, exact coverage, timezone and entitlement per instrument. Global
   cash-index support does not prove exchange futures support.
5. Missing global futures: a licensed provider such as Databento is a
   candidate, not an activated dependency. Obtain coverage/terms/cost approval
   before subscriptions; family Telegram use is not automatically covered
   by an individual display entitlement.
6. Economic calendar/macro news: Trading Economics API candidate; requires
   approved credentials and display/redistribution terms. Watchlist filings
   reuse official adapters. Existing Google News RSS cache is not a complete
   verified live international news service. No Forex Factory scraping.
7. Index drivers: obtain official, effective-dated weights. If unavailable,
   label Top gainers/losers and relative performers, not weighted drivers.

## Shared acquisition and storage

Providers -> instrument-normalized acquisition -> validation -> canonical
history/latest quote cache -> shared analytics -> Home/Research/Telegram.
No card should independently download the same provider data.

Use exchange/segment/type/underlying/expiry/currency/unit in instrument
identity. Use unique keys for EOD instrument+session, candles
instrument+interval+timestamp, news provider+ID, calendar provider+event ID.
Store provider quote time separately from received time. Calendar release
revisions update/version the same event, rather than becoming new events.
Source audit archives are evidence, not a competing queryable master.

Quotes: keep one shared latest-value cache; selectively retain agreed bars
or research snapshots, not every UI poll/tick without a retention budget.
Never delete existing history as part of this project. New retention rules
need review before destructive cleanup is enabled.

## Refresh and failure rules (proposed, subject to provider limits)

- Live: stream where entitled; bounded batch polling otherwise, measured
  rate limits, exponential backoff, no client-per-card provider requests.
- News/calendar: bounded central polling or subscription updates supported
  by the purchased plan, with published/revised/fetched timestamps.
- Cash, delivery, official indices, F&O EOD and FII/DII: scheduled publication
  checks, completeness gates and idempotent retries. Do not infer one table's
  freshness from another table's newest date.
- Status: LIVE, DELAYED, CLOSED, STALE, UNAVAILABLE; exchange-specific holidays,
  daily breaks, DST and contract roll rules determine status, not weekday alone.
- A fallback preserves its own provider, latency, units and status labels;
  do not mix different contract fields or call fallback EOD live.
- PostgreSQL snapshots and backups remain distinct from GitHub code backup.
  Home status must expose latest coverage, refresh failure and recovery state.
- A Mac-only collector requires the Mac/runtime/network to be running.
  Always-on unattended service requires separately approved hosting.

## Summary integrity and implementation sequence

1. Restore read-only DB access; inventory dates, gaps and symbol coverage.
2. Verify Upstox India/MCX/global payloads without exposing credentials.
3. Confirm external provider coverage, credentials, costs and usage rights.
4. Implement shared acquisition/cache/provenance, then Home projections.
5. Wire approved Twin Pulse layout, index/member drill-down, F&O groups and
   evidence badges. Keep scanners and watchlist last.
6. Summary only consumes validated structured evidence; separate observed
   facts from interpretation, identify missing data, link source evidence,
   and do not assign unsupported market probabilities or infer institutional
   ownership from delivery/OBV.
7. Verify duplicate prevention, same-expiry baselines, rollover, partial
   membership, timestamp alignment, holidays, source outages, mobile layout,
   Home/Research/Telegram consistency and backup restoration.

Official documentation checked: Upstox Full Market Quotes and Instruments;
Trading Economics Get Started; Databento live-data licensing documentation.

## Read-only runtime audit, 2026-10-24 (after user startup/login)

Database connection and active Upstox token verified. No credential values
were printed, no trades/subscriptions performed, and no database writes made.

| Store | Observed coverage |
| --- | --- |
| Cash prices | 3,728,347 rows; 4,012 distinct historical symbols; 2016-01-01 through 2026-10-23 |
| Latest delivery | 3,194 values / 3,446 latest price records; 252 absent values are BE/BZ series records, not zero delivery |
| F&O OI (includes options) | 5,356,916 rows; 228 historical symbols; 2026-04-06 through 2026-10-23 |
| Latest stock futures | 213 symbols; 635 expiry rows; OI and change-in-OI present |
| FII/DII | 76 dates; 2026-06-01 through 2026-10-23; gross buy/sell/net arithmetic passed 0.02 tolerance for all stored rows |
| Official index history | 52 distinct indices; 12,757 rows; 2025-10-27 through 2026-10-23; not equal history for every index |
| Membership | 4,325 index/member relationships across 53 index names; these are not 4,325 unique stocks |
| Monthly returns | 240,944 records, year values 2016 through 2026; not proof of ten complete years per stock |

At first audit GCD Radar latest batch was 2026-10-22 with zero processing
errors; Nifty Smallcap 250 latest official close was also 2026-10-22.
These require freshness/reconciliation checks, not fabricated backfill.

Actual read-only quote probes:

- NSE Nifty50 and two current stock futures (RELIANCE and M&M) returned 200.
  Actual futures OI was present. This is sample capability, not full-universe
  coverage. Current shared quote helper still drops OI.
- MCX standard GOLD and SILVER Dec2026 contracts returned 200 with price/OI.
  Provider master unit strings alone are insufficient to establish display
  price multipliers; confirm MCX quotation specifications before ₹/10g or ₹/kg.
- Global master contains 13 entries. Individual full-quote requests returned
  200 with prices for HANG SENG, DOW JONES, FTSE100, S&P, GIFT NIFTY, DAX,
  US Tech100, CAC40, US30 and NIKKEI225.
- USDINR, Brent BZUSD and WTI CLUSD global keys returned 400 UDAPI1087.
  A mixed request containing them failed as a whole. Isolate unsupported
  instruments, retain explicit errors and avoid rejecting valid peers.
- Global master latency metadata includes 20/120/900 Seconds; documentation
  describes refresh cadence. Do not assume it establishes exchange delay or
  verified real-time entitlement. Index/indicator entries do not establish
  named-expiry ES/NQ or commodity futures coverage.
- Saturday response timestamps were current while last_trade_time referred
  to the prior session. Cache/response time cannot prove a fresh trade.
  Trading-session status and both timestamps must be preserved.

No external global/news provider was activated. Actual entitlement and
publication/redistribution rights remain prerequisites for wider coverage.

## Implemented and verified 2026-10-24

- Home now reads `/api/home/overview`, `/markets`, `/index-members`.
  India/global pulses, compact stock-to-research search, commodity/FX units,
  52 official-index tiles with member drill-down, cash heatmap, sector rotation,
  F&O maps, FII/DII gross/net/trend totals, official releases, seasonality,
  GCD, participation, then scanners and watchlist are connected.
- Shared server cache: one background acquisition, 120-second refresh/failure
  backoff, last successful snapshot retained with original timestamps.
  Browser polling never makes a provider request per card. It does not send
  Telegram or start scans. Cache is per API process, not a new history store.
- Actual full quote acquisition: 52 India indices, 213 named stock-futures
  contracts, 10 provider global index/indicator entries, MCX GOLD/SILVER.
  Snapshot OI is compared with the same expiry's prior stored session; missing
  previous-session/OI fails classification. Rollover warnings remain visible.
  Provider snapshot OI is not independently timestamped tick data, and may
  differ from official final EOD OI. Keep quote and completed modes separate.
- Yahoo fallback: USDINR, WTI/Brent, global metal/energy contracts, dollar
  index, US10Y yield and four US rolling futures series. Validate type,
  currency, age, timestamps and quote versus same-series daily history.
  Never label Yahoo LIVE or claim named-expiry roll consistency.
- USDINR additionally compared with ECB's independent daily cross-rate
  (INR-per-EUR / USD-per-EUR). Different fixing/quote times remain explicit;
  this is not same-instant independent verification. No independent matching
  crude futures feed is available. WTI internal consistency passed; Brent
  and Natural Gas quote/history conflicts are withheld, not fabricated.
- Official Fed/ECB headline feeds work. BLS official calendar returns HTTP
  error in this environment. Upcoming events and licensed full international
  breaking news/consensus remain explicit source gaps, not empty-calendar
  assertions or guessed information. No Forex Factory scraping.
- Nifty Smallcap250 repaired with official history refresh: 241 closes,
  through 2026-10-23. Existing daily pipeline completed GCD: 4012 universe,
  2768 analysed, 30137 windows, zero processing errors. It was delayed behind
  scanners, not a reason to launch a competing GCD job.
- Fixed scanner-context provenance: catch-up runs used execution date as
  candle date. Context now stores each symbol's actual newest candle date.
  Recomputed 1590 contexts, zero failures, correctly dated 2026-10-23 rather
  than Saturday 2026-10-24. No old price history was deleted/relabelled.
- Every display subset discloses scope; no false weighted contribution,
  full-universe ranking or live institutional-flow inference. Support and
  resistance remain deliberately excluded. Official weights unavailable.

## Activation / external limitations

Source tests/build and isolated localhost QA are distinct from the managed
live app. Runtime folder permission was not granted to this turn. The user
must run the existing JOVADO launcher to deploy the updated source. Do not
bypass this restriction or report that localhost:3010 is already updated.
Launcher now opens Home rather than /indices. No GitHub commit/push was
requested for this change. Current provider configuration needs a running
Mac, internet and a valid Upstox session. True continuously live licensed
global/news/calendar coverage is not promised or purchased.

Verification: 610 backend tests passed (two existing dependency deprecation
warnings), production Next build and targeted Home lint passed. Source QA
API returned HTTP200 for overview/markets/index-members. Chrome index click
showed Auto draggers with shared dated flow/GCD/seasonality and same-session
vs-Nifty values; quote mode displayed 213 contracts. Checked dark desktop
1470px and light/dark mobile375px: document width matched viewport, no
horizontal overflow. Restored original theme/viewport after testing.
Preview screenshot: /tmp/jovado-home-preview.png (source QA, not live3010).
An existing monitor test was made deterministic at its exact15-minute
cooldown boundary by freezing preparation-time jitter in the test fixture;
production Telegram behavior was not changed.

## Home alignment revision — 2026-10-25

Inspected the user's Chrome Home at localhost3010. Prices were present for
all ten global instruments and four US futures; the repeated unavailable
text concerned daily chart history, not missing quote prices. Before the
revision paired India/global cards measured858px and index/sector cards
2369px after a member drill-down: grid stretch plus unlimited child content.

- Shared440px compact research sections, equal-width paired columns, fixed
  heading/body/footer structure, accessible internal scroll and explicit
  full-width expand/collapse. Operational footer remains content-sized.
- Smaller heading/quote typography; quote tiles have a shared minimum size.
  Source/contract/history explanations are retained behind disclosure.
  No data store or research calculation was deleted. Removed visible
  "Twin Pulse" branding in favour of "Market overview".
- Summary now states actual named futures moves (lower/higher/mixed),
  selected commodity changes and dated net institutional amounts. Missing,
  stale and mismatched-session evidence is excluded; no positive-count
  filler or invented commentary for absent feeds. Six Node tests cover it.
- Direct global-history Upstox probe rejected the instrument (HTTP400,
  UDAPI1021). Added cached, currency-validated Yahoo daily cash-index
  history for7 verified exact identities. Date/value mismatch blocks chart
  attachment; provenance remains separate from the Upstox price feed.
  Verified20 closes each for HangSeng, Dow, FTSE, S&P, DAX, CAC and Nikkei.
  GIFT, US Tech100 and US30 retain their valid quotes/day ranges; no unverified
  substitute chart. Status is disclosed rather than repeated empty-chart text.
- Backend suite613 passing. UI summary tests6 passing. Production build and
  targeted lint passing; desktop/mobile layout and expand/collapse checked.
  Main managed runtime activation still requires the user's launcher; runtime
  folder permission was not granted. Do not claim live3010 is already updated.

Design references: Carbon disclosures (overview first, details on demand):
https://www.carbondesignsystem.com/building-blocks/core/patterns/disclosures
and TradingView's grouped world-market overview:
https://www.tradingview.com/markets/indices/quotes-all/
