# F&O workspace comparison and remaining scope — 30 October 2026

## Implemented interaction

The workspace now has positioning buttons, combined symbol/expiry/priority/rollover filters, numeric sorting and reset. Stock names open Research F&O; a separate preview action retains the embedded detail workflow. Home, workspace and Research retain their existing shared calculations. Available expiry filtering does not acquire additional futures expiries: the current summary projection contains nearest-expiry contracts.

## Reference products examined

- [Sensibull Open Interest feature documentation](https://blog.sensibull.com/2024/03/08/enhanced-open-interest-page/): custom observation windows, multi-expiry OI, OI-versus-time and four futures buildup categories. These are useful reference capabilities, not evidence that our existing snapshots support intraday replay or arbitrary history windows.
- [Upstox F&O ban list](https://upstox.com/fno-ban-list/): separate ban list, possible entrants, possible exits, previous/current utilization and sortable security list. At inspection its visible update date was 28 October, so its displayed stocks were not used as today's official restriction reference.
- [NSE Clearing position limits](https://www.nseclearing.in/risk-management/equity-derivatives/position-limits) and [NCL January 2026 FAQ, question 9](https://www.nseclearing.in/sites/default/files/2026-01/Recent_changes_in_Equity_Derivative_segment_focusing_on_position_limits,_Limit_Monitoring,_and_Securities_in_Ban_Period.pdf): the applicable entry test is end-of-day market-wide FutEq OI above 95% of MWPL, effective next day; normal trading resumes at 80%. Official daily ban membership remains authoritative.

## Next required data layer: restrictions and proximity watch

Keep three distinct views: In ban, Near entry, Near exit. Each row needs official membership/effective trade date, utilization report date, previous comparable utilization, percentage-point movement, distance to the relevant threshold and source freshness. Proposed application watch bands are at least 90% utilization for securities not officially in ban, and at most 85% for officially banned securities. These are configurable proximity bands, not exchange rules or forecasts. If two compatible sessions exist, show rising/falling trend separately; never promise a number of days to entry/exit. A non-banned security above the entry threshold still requires the official dated list for its actual status.

Acquire and archive the official ban file and compatible combined FutEq/MWPL report. Validate report schema, units, symbol identity, reference date, effective trade date and exchange coverage before publishing status. The direct NCL linked CSV request timed out during this review; current file contents and utilization schema were not established. Do not substitute scraped provider numbers or raw option OI. A valid empty list, a failed source and an old list need distinct states.

Publish one backend projection for Home, workspace and Research, plus source health in Data Health. Add status/threshold/history tests and compare real official records before declaring this part complete. Restriction status is separate from F&O eligibility and stock entry/removal from the derivatives universe.

## Other useful additions after the restriction feed

1. All-expiry futures comparison and calendar-spread context, once shared endpoints provide those contracts with matched baselines. The existing embedded Research table already has imported multiple-expiry records; the summary filter currently does not.
2. An explicit intraday observation-window selector after retained compatible observations exist. Daily change and a 15-minute change must never share an unlabeled comparison baseline.
3. Live stock option chains with coverage/expiry controls, then IV history and IV percentile only when sufficiently comparable history has been collected. Existing live index chains and imported stock chains retain their stated boundaries.

Scanner redesign, automated scanner scheduling, Telegram wiring and user-defined technical logic remain outside this interaction change. Financial download workers were not modified.
