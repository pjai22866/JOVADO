# Research cockpit

The stock research route retains all previous detail while making Overview
chart-first. The price snapshot uses the existing confirmed candle data plus
dated broker quote previews; historical evidence never becomes a live quote.

## Navigation and sources

- Overview: dominant chart, canonical Daily/Weekly trend checklist, dated
  completed-session participation, three historical month profiles, GCD
  window, F&O eligibility/context, peers and source-labelled recent updates.
- Delivery retains the full participation panel and all volume/OBV detail.
- Seasonality retains the complete existing history and current progress.
- GCD embeds the same Cycle Explorer as Scan with the selected symbol; its
  history gate and validation rules are unchanged. A rejected evidence gate
  is displayed with its real reason, not replaced by a synthetic cycle.
- Financials fetches Yahoo statements only when opened. Annual/quarterly
  income, balance sheet and cash flow are independently available or missing.
  Values retain original source units, dates, currency and nulls. Neither
  consolidation basis nor missing quarters are inferred. Cache: 30 minutes,
  maximum 64 entries. All returned statement rows are accessible.
- Peers has dated closes, actual last-20-session average volume and 1M/3M/1Y
  returns. Peer names open their own Research pages.
- News now opens company filings/media and industry coverage; media search
  hits require an explicit company-name or unambiguous ticker mention.
- Corp action retains the old deep link and every existing detail section.
- All-timeframe technical evidence and trade-setup panels remain available
  in an expandable section; the full Technical Analyzer is still separate.

## Verified data gaps

DEEDEV has only two completed samples in several seasonal months and does not
meet the GCD 4-year/60%-win evidence gate. Show the observed seasonal numbers
with the insufficient-sample label; do not assert a confirmed edge.

DEEDEV returned annual income, balance and cash flow, and some quarterly
income/balance periods during verification. Its quarterly cash flow was
unavailable. Missing source coverage must not become a zero or repeated annual
value.

Promoter holdings are backed by NSE master filings. Separate FII/DII ownership,
pledge and insider transaction parsing is still pending a verified source
adapter. The NSE XBRL archive timed out during verification. No estimates,
insider-as-promoter substitutions, paid-feed claims or inferred ownership
breakdowns have been added. Yahoo does not declare a consolidation basis in
this adapter, so the UI cannot offer a verified consolidated/standalone toggle.

## Verification

Financial serialization tests cover partial availability, identity mismatch,
real zero versus NaN, source units/EPS and exclusion of future periods. Existing
snapshot tests cover timestamps, sample volatility and historical labeling.
Production activation uses the normal user-owned JOVADO launcher; temporary QA
instances run without background scheduler/collector lifespan hooks.

## Chart and evidence refinement — 29-10-2026

The approved chart order is Price → Volume → RSI, with contiguous pane indices
and compact scale margins. Volume remains above RSI, including after indicator
toggles and timeframe changes. Full screen is an explicit top-level chart action
with native fullscreen and a keyboard-accessible expanded fallback. Exit/Esc
restores the same chart instance and focus; draws and indicator preferences stay
in the existing persistence path.

The sidebar displays Monthly, Weekly, Daily, 1H and 15m Trend, Health and RSI,
plus the existing Delivery/OBV/volume evidence. Unavailable/stale calculations
are not replaced with ready values. Health is described relative to the trend,
so a healthy bearish trend must not be presented as bullish.

### Agreed later follow-up

Add verified timeframe-specific levels to these five rows in a later change.
Keep this separate from the present layout work: do not insert speculative
support/resistance values or change the Technical Analyzer's level rules now.
Remind the user of this follow-up when reviewing this chart refinement.


### Overview evidence cards — 29-10-2026

- Delivery uses the existing dated Market Participation snapshot for latest/5D/20D delivery, volume, OBV divergence, turnover and sparkline. Expandable evidence preserves staircase and dry-up context without claiming institutional identity.
- Overview Seasonality now calls the same monthly-return master detail endpoint as the full Seasonality tab. Three-month means/medians/sample counts, matched-year Nifty alpha and worst returns share that source. The endpoint also exposes the stored MTD price date; current-month progress remains separate from historical full months. Calendar-month sample counts can differ from GCD date-window years and are labelled separately.
- F&O uses structured canonical same-contract buildup, expiry and reference/current session dates. Changes are not borrowed from the legacy unthresholded F&O endpoint. Daily/Weekly trend alignment describes direction only; multi-day contract continuity remains unverified.
- GCD keeps the engine’s five checks, held-out results, adverse risk magnitudes and tracked outcomes. A boundary is shown only when the selected anchor has a dated outcome; no weekday-only estimate is invented.
- Financial statements load on proximity to the Overview card and retain the existing bounded source cache. YoY needs a matching year-ago quarter (within seven days), with a positive baseline; no adjacent-quarter substitution or growth from zero/loss denominators. Margins use operating income/revenue; annual OCF, FCF and debt carry their own reporting periods. INR figures are converted to crore only when the source currency is INR; statement basis remains source-labelled.

### Reuse the full-tab verdicts

Overview Delivery and F&O reuse `ContextVerdictContent` with the exact canonical verdict passed to their full tabs, including status, direction, alignment and confirmed date. Seasonality shares `SeasonalitySummaryContent` and the same backend sentence with the full tab. GCD displays `decision_context.summary` verbatim. The previous locally composed seasonal ranking sentence and shortened GCD sentence are removed; missing verdicts are labelled unavailable instead of being recalculated. Existing financial summary remains unchanged.
