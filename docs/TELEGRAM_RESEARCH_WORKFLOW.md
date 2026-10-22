# Telegram research workflow

Approved scope: completed-close Market Pulse+, sector and stock Flow Watch,
Saturday GCD planning, full next-month Seasonality, private watchlist changes,
and on-demand research. Support/resistance and `/levels` are excluded pending review.

## Schedule (Asia/Kolkata)

- NSE market days 08:45: market overview and stock/flow queue.
- Saturday 09:00: GCD covering 14 calendar dates, divided into two 7-day windows.
- From the 25th through month-end, after verified daily refresh: one full
  next-month Seasonality plan. The first presentation is frozen in
  `india.market_reports` for consistent failed-part retries.
- After verified daily refresh: watchlist changes to PERSONAL recipients only.
  Initial observations establish a baseline without alerts.

The local worker needs the Mac, network and PostgreSQL. Sleep or shutdown can
delay delivery beyond 09:00. The launcher copies updated backend/scripts,
applies migrations and installs the schedule.

## Data and interpretation

Every message part carries its source date. Monthly cards disclose historical
month-through and independent price, delivery, F&O and GCD dates. Missing checks
cannot qualify for priority. Index comparisons use local official closes;
stocks use matching benchmark endpoint dates. Weekly context includes the
current week formed from completed daily candles.

GCD historical win rate stays separate from current checks. Priority requires
validated evidence, seasonal and Daily/Weekly alignment, supportive regime,
participation, current delivery and ₹1Cr 20D average turnover. Seasonality
priority requires positive median, 70% historical wins, 5% average return,
3 years, liquidity, bullish structure and current flow. Other names remain in
Prepare or reference groups. Compact reference rows link to stock commands.

`india.telegram_watchlist_state` stores last observed evidence and date only.
Market history is not duplicated. Failed watchlist delivery preserves previous
state. Existing delivery event keys suppress successful repeats.

## Commands and privacy

`/market`, `/flow SYMBOL`, `/research SYMBOL`, `/gcd SYMBOL`,
`/seasonality SYMBOL`. Personal modes accept bare symbols until `/exit`.
New group commands use the existing member-only reply transport. Personal
watchlist data never goes to groups. `/seasonality plan` stays compact;
`plan all` opens the complete planner. Large lists use numbered messages below
Telegram's size limit. Provider rate limits receive one bounded retry.

## Activation and checks

Migration `b2d4f6a8c012` adds watchlist state. Run `JOVADO.command` to install
updated runtime and schedules. Tests cover dates, holidays, stale/missing
reports, splitting, planner coverage, command suffixes, private watchlist
delivery, failed-state preservation and provider rate limits.
