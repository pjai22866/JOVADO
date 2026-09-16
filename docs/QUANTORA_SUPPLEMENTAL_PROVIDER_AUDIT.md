# Quantora supplemental-provider audit

Audit date: 2026-09-15 IST

Scope: raw/context inputs needed by JOVADO Research v2. Quantora verdicts,
scores, setups, trend labels, support/resistance calculations, and other
decision outputs are explicitly excluded.

## Audited legacy store

Read-only source:
`/Users/jaimin/Downloads/JAIMIN PYTHON/scanner and delivery data/data/nse.db`

| Dataset | Rows | Symbols | Coverage at audit | JOVADO disposition |
| --- | ---: | ---: | --- | --- |
| Cash OHLCV + delivery | 3,374,734 | 3,375 | 2019-08-23 to 2026-09-14 | Safe raw import; delivery is joined only to canonical confirmed Daily candle IDs. |
| Sector/industry | 2,537 | 2,537 | No per-row source/retrieval timestamp | Fallback enrichment only; not treated as current exchange truth. |
| Monthly returns | 216,730 | 2,201 | 2016-07 to 2026-09 | Not imported into canonical analysis. JOVADO derives returns from confirmed canonical Daily closes and excludes the forming month. |
| F&O EOD OI | 4,365,797 | 224 | 2026-04-06 to 2026-09-11 | Safe raw import with explicit freshness gate. At audit it is STALE versus cash through 2026-09-14, so no current F&O conclusion is calculated. |
| F&O candles | 870,302 | 219 | through 2026-09-15 15:25 IST | Not required by this phase; live/confirmed candles continue through canonical Upstox acquisition. |

QA symbols in the legacy raw store:

- RELIANCE: sector Energy; industry Oil & Gas Refining & Marketing; F&O rows present through 2026-09-11.
- RADHIKAJWE: sector Consumer Cyclical; industry Luxury Goods; no F&O rows.
- DEEPINDS: sector Energy; industry Oil & Gas E&P; no F&O rows.
- PRABHA: sector Energy; industry Oil & Gas E&P; no seasonality rows and no F&O rows.

## Source-by-source findings

### Delivery and cash EOD

- Legacy source: NSE full security bhavcopy / security-wise delivery archive.
- Raw fields used: trading date, OHLC, total traded quantity, delivery percentage.
- Cadence: one confirmed row per completed NSE cash session, normally after market close.
- Credentials: none for the archive file.
- Quality limits: imported rows do not preserve the original HTTP retrieval timestamp.
- JOVADO rule: a delivery row is usable only when its date maps to an exact
  canonical confirmed Daily candle ID. A lag is returned as `STALE`; missing or
  unaligned rows stay explicit.

Official report catalogue: <https://www.nseindia.com/all-reports>

### Company identity, sector, industry, market cap, and valuation facts

- Legacy source: Yahoo Finance through `yfinance.Ticker(...).get_info()`.
- Cadence: request-time enrichment with a 30-minute process cache in JOVADO.
- Credentials: none.
- Quality limits: not exchange-authoritative, and fields may be delayed, missing,
  or restated without an effective-date history.
- JOVADO rule: verify returned NSE symbol, exchange, and equity quote type before
  exposing the fields. Return `UNAVAILABLE`/`INVALID` rather than an all-null
  success. Provider and retrieval time are shown in the canonical supplemental
  contract.

yfinance API reference: <https://github.com/ranaroussi/yfinance/blob/main/doc/source/reference/yfinance.stock.rst>

### Seasonality

- Legacy source: ten years of Yahoo monthly history and `Close.pct_change()`.
- Quality problem: the old table can contain the still-forming current month as
  if it were final; its adjustment basis and source retrieval time are not stored.
- JOVADO rule: do not reuse the legacy `monthly_returns` output. Recalculate from
  canonical confirmed Daily closes, exclude the first partial listing month, and
  keep any forming-month preview outside historical statistics.

### F&O eligibility, futures, and options OI

- Legacy raw source: NSE F&O bhavcopy archive.
- Eligibility reference: current Upstox NSE BOD instrument master; only NSE F&O
  contracts whose underlying type is equity.
- Cadence: Upstox documents the BOD instrument master as refreshed around 06:00;
  the bhavcopy is completed-session EOD data.
- Credentials: BOD master and archive files need no access token. Live option-chain
  data is a separate Upstox-token flow and is not silently substituted here.
- JOVADO rule: `NOT_ELIGIBLE`, `UNKNOWN`, `STALE`, `INVALID`, and `UNAVAILABLE`
  remain distinct. Stale bhavcopy rows do not produce a fresh positioning verdict.

Upstox instrument documentation: <https://upstox.com/developer/api-documentation/instruments/>

## Canonical ownership

The supplemental adapter supplies only raw observations and provenance to the
clean-room Research v2 orchestrator. It never imports legacy conclusions. The
Research page reads the canonical endpoint first, so loading PostgreSQL raw rows
cannot accidentally reactivate legacy overview calculations.
