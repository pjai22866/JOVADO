# User Scanner Logic V1

This document records the eleven rule blocks supplied by the user on
2026-09-24.  They are implemented in
`backend/app/domains/research_v2/external_scanners.py` as a deterministic,
provider-neutral engine.

The engine is intentionally separate from a Chartink source snapshot:

- A Chartink result is a **raw membership list** and is never edited by
  JOVADO's own analysis.
- These rules are **JOVADO evaluations** against canonical daily/intraday
  candles and explicit supplemental inputs.
- A missing provider input returns `DATA_REQUIRED`; it never becomes a false
  `NO_MATCH` or a guessed `MATCH`.

| Rule | JOVADO name | Cadence | Notes |
|---|---|---|---|
| 01 | Daily Momentum Burst | EOD | +5% daily move after two quiet sessions |
| 02 | Hourly EMA Coil | Intraday | EMA 20/50/100 within 0.5% of close |
| 03 | RVB Expansion | EOD | Existing RVB concept plus original ₹300cr cap filter |
| 04 | Weekly Trend Template | EOD | Formula is transcribed as supplied, including its unusual daily-vs-weekly term |
| 05 | 21-Day Volume Breakout | EOD | Fresh 21-day close breakout, 1.5x 21-day volume |
| 06 | 21-Day Volume Breakout (duplicate source rule) | EOD | Exact duplicate of rule 05; preserves source provenance without double-calculating |
| 07 | Session Momentum | Intraday | Exact Chartink session candle numbering: 15m 19–22 and 5m 67–74 |
| 08 | Liquid Inside Bar | EOD | Strict inside bar, close > ₹100, volume > 100,000 |
| 09 | EMA20 Microstructure | EOD | Needs buyer/seller initiated-trade counts, which are not in current canonical candles |
| 10 | Three-Week Tight | EOD | Tight 3-week closes plus 3-month-low / liquidity context |
| 11 | 250-Day Trend Template | EOD | Needs clarification/mapping for source reference `{33489}` |

## Required next wiring

1. Store each external scanner's raw CSV snapshot with source URL, market
   date, source count and checksum.
2. Bind EOD rules 01/03/04/05/06/08/10 to the daily post-market pipeline.
3. Bind rules 02/07 only to completed Upstox intraday candles; do not use an
   open candle for an alert.
4. Add a supported buyer/seller-initiated trade feed before enabling rule 09.
5. Identify what Chartink reference `{33489}` represents before enabling rule
   11.  Until then it correctly remains `DATA_REQUIRED`.
