# Delivery continuity scanner — 22 November 2026

Approved implementation follows the user's screenshot-based Delivery Trend mockup. Existing `/scan/delivery-shortlist` and Scan subtab remain the entry points. No Telegram messages, policies or schedules were enabled.

## Calculation and presentation

- 5/10/15/20 regular-session windows include the selected completed session; weighted percentage uses total deliverable shares divided by total traded shares. Average quantities and estimated-record counts are retained.
- Four disjoint five-session blocks expose recent improvement against older weakness, avoiding four overlapping windows being treated as independent confirmations.
- Each of the latest five quantities is checked against its own prior twenty regular sessions. Unknown dated series, gaps and invalid observations remain unavailable. The largest day's share of five-session quantity exposes concentration. Five-session average volume uses the preceding twenty sessions, excluding those five.
- Descriptive labels: sustained improvement requires strictly increasing average quantity across four blocks and latest block delivery share at least oldest block share; persistent weakness requires decreasing quantities. Recent recovery, fading strength, isolated >=50% day concentration and mixed evidence remain distinct. Rules are not a performance claim.
- Bullish/Bearish KPI categories combine sustained quantity direction with unrounded daily SMA structure and shared OBV/no-opposing-divergence. Latest-day 1.5x activity is no longer mandatory for these continuity categories. Original spike classification, checks, facts and reasons are preserved in the selected-stock details.
- Mixed, Pending, Stale and T2T/N.A. have separate counts. Continuity Pending can exceed legacy core-input Pending; the overview uses mutually exclusive review-category totals.
- Seasonality uses the selected session's calendar month and completed earlier years only; mean return, positive-year percentage, sample size and last year are visible. Fewer than three observations is insufficient history. It is optional supporting context, not an entry gate.
- Weekly context comes only from the same-date stored Smart Engine weekly analysis and is labelled with its cache date. No stale cached week is silently substituted. Daily structure uses the same SMA calculation as the existing scanner.
- Sector breadth shows sustained / evaluated / total, explicit unavailable/ineligible counts and small samples. Not weighted by company count into an accumulation assertion.
- Filters and category-card changes are staged until Run filters. Identical table column widths and cell padding; horizontal overflow is contained at narrower desktop sizes, panels reflow on smaller screens.

## Verification

- 76 targeted tests passed, including unequal-volume weighted percentages, fixed missing slots, dated T2T/unknown regimes, overlapping vs disjoint windows, short recovery against weak long history, fading strength, day concentration, no mandatory latest-volume spike, and unrounded SMA decisions.
- Production frontend build passed.
- Full stored universe: 3,228 stocks, 20 November completed close. Review categories: Bullish 13, Bearish 46, Early watch 910, Mixed 1,382, Pending 452, Stale 124, T2T/N.A. 301 (mutually exclusive, sum equals universe).
- Independent share-total calculations on RELIANCE, HDFCBANK and TATASTEEL match the 5/10/15/20 weighted outputs; historical November mean returns also matched independent source-table aggregation. HFCL retained mandatory-delivery / missing-history handling. This verifies formulas against stored dated inputs, not a StockeZee result match or trading efficacy.
- Official dated NSE series coverage expanded from 21 to 25 sessions, 15 October–20 November 2026; all 25 official archives validated, zero pending. Only settlement-series fields were backfilled, not prices/quantities or alert outcomes. Five-session per-day baselines now have all required dates for representative normal stocks.

## Approved UI simplification (22 November)

Jaimin requested removal of the marked right-hand delivery chart and Key insights panels. The table now uses the full content width. Its main rows keep only close/5D price change, four weighted delivery percentages (one decimal), quantity direction/consistency, qualitative volume/OBV/divergence, seasonal direction/history size, daily/weekly direction and review actions. Other numerical facts remain available in the explicitly opened stock detail view; calculation and scanner rules are unchanged.

Both KPI rows now act immediately. Category cards open the exact category in the applied universe, clearing other filters so displayed group size agrees with the KPI. Overview actions open all stocks, completed calculations, available 5D delivery sorted by percentage, or sustained participants in the identified leading sector. Ordinary form and column filters still require Run filters. Details stay closed until requested, and View details navigates to the selected stock's evidence.

## Sector drill-down and Telegram report (approved 22 November)

- Sector names now immediately open their sustained stock lists, with separate All, Evaluated and Unavailable/ineligible buttons. Stock-count checks on Consumer Cyclical matched 10 / 399 / 366 / 33 respectively; Utilities correctly returned zero sustained candidates. Existing universe is retained; prior table filters are cleared for exact radar-group counts.
- Approved Butter Lemon palette: #FBF7DC / #FFFDF0 / #4D8A2E / #C8442F / #B38A00 / #332F10; 1500x1620 deterministic PNG pages.
- `delivery_radar_image.py` paginates every sustained candidate, showing price/OBV-confirmed stocks first. The 20-Nov dated reference includes all 53 candidates on three visually inspected pages; these previews were not sent to Telegram.
- `delivery_radar_delivery.py` gates sends to a verified trading day after 21:00 IST, same-day READY data, existing enabled Market Pulse recipients, and configured token. Non-trading days and previous-close substitution are rejected. The session/part/recipient ledger handles duplicate suppression; uncertain outcomes require review. The comparison baseline advances only after every recipient is confirmed SENT.
- Codex automation `tradon-delivery-radar-telegram` is ACTIVE at 21:00 IST daily. It prepares images, visually inspects all pages, and invokes the approved helper with --send. This is a local Codex schedule, requiring the computer/Codex execution environment to be available. Existing website alert policies and schedules were not modified.
- Telegram readiness checked: existing policy enabled, two enabled destinations, token configured (credentials/IDs not logged). 44 report/continuity/shortlist tests passed, including holiday skips, previous-date rejection, preview-send rejection, full pagination and delta calculations. Production frontend build passed.

## Delivery Rotation / local scheduler migration

Approved follow-up: report now includes historical-month Seasonality and Daily/Weekly structure. Sector rotation compares sustained/evaluated breadth against the previous delivered report (pp), with explicit baseline-pending status until a prior report exists. Same-session ledger retries preserve the previous-sector baseline. T2T is explicitly excluded by regime/series from Telegram candidates, and from the website's main queue; it remains separately inspectable globally and per sector. Sector Main and Unavailable counts exclude T2T to avoid mixed lists.

The Codex automation `tradon-delivery-radar-telegram` was deleted after installing and verifying `com.jaimin.jovado.delivery-radar`. This is the same launchd/runtime/Docker/PostgreSQL-lock approach as other local Telegram reports. Primary check 21:00 IST, pending-data retries 21:15 / 21:30 / 22:00; same session/recipient/part ledger prevents duplicate sends. Runtime reports and comparison state now live in Application Support/JOVADO/runtime/reports/delivery-radar, avoiding Documents access from launchd. `worker:delivery` operational state and Alerts control-center workflow were added.

Verified installed and loaded schedule; next eligible check 23-Nov-2026 21:00 IST. No immediate live worker was run: automatic action review rejected the live kickstart because it might send an unrequested test message. The supported no-send runtime dry-run instead completed with NO_TRADING_SESSION and sent=0 on Sunday 22-Nov. No credentials/recipient IDs were printed. All three updated dated preview pages were visually inspected. Production build and targeted calculation/report/shell tests passed, including T2T defense, breadth baseline behavior, same-session retry preservation and holiday/date gates.
