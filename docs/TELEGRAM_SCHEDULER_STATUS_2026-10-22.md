# Telegram scheduler repair — 22 October 2026

## Cause and fix

The morning worker log showed `read-only variable: status`. Four zsh workers assigned Docker health to zsh's built-in read-only `status` parameter. They now use the task-specific `jovado_db_health` variable:

- `run_morning_market_pulse.sh`
- `run_weekly_market_report.sh`
- `run_fno_candle_refresh.sh`
- `run_monthly_seasonality_refresh.sh`

Twelve regression checks execute the actual health loops for healthy/unhealthy states and syntax-check each complete worker. They never call Docker, Telegram or data jobs. Full backend result: **552 passed**.

## Activation boundary

Source scripts are fixed. Direct permission to replace the four protected runtime scripts was not granted. The user must run the existing `JOVADO.command` once to copy them through the normal launcher. This does not change alert rules or authorize a test broadcast. Do not claim a successful scheduled send until a delivery/run record proves it.

## Approved schedule, subject to activation and available host/data

- Market-day Market Pulse+: 08:45 IST.
- Saturday GCD 7/14-day planner: 09:00 IST through the morning worker.
- Daily refresh: 18:45, retry 19:15; qualifying GCD and personal watchlist-change alerts follow successful computation, not a guaranteed fixed send minute.
- Seasonality monthly planner: the first verified daily batch dated the 25th or later, with event-key deduplication. On the current calendar its next eligible November planning batch is Monday 26 October 2026.
- F&O candle worker: weekdays 16:10, validating completed-session evidence.
- Local Mac, network and Docker availability remain prerequisites; this is not a cloud scheduler.

At inspection, GCD/Seasonality/Market Pulse policies were enabled for one personal and one group recipient. No policies were changed and no research test messages were broadcast during this repair.
