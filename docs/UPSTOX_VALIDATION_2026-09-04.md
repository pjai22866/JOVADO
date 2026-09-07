# Upstox Chart Intelligence validation — 2026-09-04

Status: passed for guarded RELIANCE M/W/D/1H/15m historical-candle samples. This record contains no credentials, account identity, or authorization headers.

## Scope

- Official Upstox NSE instrument master lookup.
- Read-only Upstox V3 historical-candle requests.
- Instrument: `RELIANCE`.
- Verified instrument key: `NSE_EQ|INE002A01018`.
- Shared analysis boundary: `2026-09-04T16:41:23.668685+00:00`.
- No backend service, PostgreSQL connection, write, order, quote subscription, or live-trading action.

## Results

| Timeframe | Closed bars | Minimum | Earliest close | Latest close | Ordered | Unique | Closed-only |
|---|---:|---:|---|---|---|---|---|
| 15m | 500 | 55 | 2026-08-07 09:30 IST | 2026-09-03 15:30 IST | Yes | Yes | Yes |
| 1H | 399 | 55 | 2026-06-16 10:15 IST | 2026-09-03 15:30 IST | Yes | Yes | Yes |
| D | 1244 | 55 | — | 2026-09-03 15:30 IST | Yes | Yes | Yes |
| W | 261 | 30 | — | 2026-08-28 15:30 IST | Yes | Yes | Yes |
| M | 61 | 15 | — | 2026-08-31 15:30 IST | Yes | Yes | Yes |

The first historical-only run stopped at the 2026-09-03 completed session. Upstox exposes the current trading day through its separate Intraday Candle V3 route. The adapter now merges that current-session response with historical rows, applies the same closed-candle gate, and deduplicates by candle close/trading date. A post-close rerun successfully included 2026-09-04 through 15:30 IST: Daily 1245 bars, 1H 406 bars, and 15m 525 bars.

The historical endpoint returned the last completed session rather than the current session. The adapter preserved that result and did not manufacture a current-day candle.

## Semantic defect found and fixed

Upstox's regular NSE hourly series includes a final candle timestamped `15:15 IST`. Treating every hourly timestamp as a full one-hour bar incorrectly produced a `16:15 IST` close. For regular NSE sessions that last bar is truncated by the `15:30 IST` market close.

The adapter now:

- accepts regular NSE intraday opens from 09:15 through 15:15 IST;
- computes interval closes normally;
- clamps an hourly interval to the regular 15:30 IST session close;
- excludes the last bar until that close is at or before the frozen `as_of`;
- records `regular_nse_session_close_assumed` in quality lineage;
- has a dedicated regression fixture for the 15:15 → 15:30 rule.

The validation then passed again with both latest closes at 15:30 IST.

## Remaining limits

- The regular-session clamp does not yet model Muhurat/special sessions or unexpected exchange schedule changes; a versioned NSE exchange calendar remains required.
- This validates one liquid NSE equity and two intraday intervals, not the full universe.
- Token validity remains daily and is not equivalent to durable provider health.
- Weekly and Monthly are derived from Upstox Daily candles; incomplete current periods are excluded. Upstox corporate-action adjustment semantics remain unverified and are explicitly flagged in report lineage.
- No local SQLite database exists in either supplied legacy source tree, and no PostgreSQL data was opened. Daily+ parity requires an approved data snapshot or clean ingestion source.
- The application live-acquisition route remains disabled.

## Re-run command

From the JOVADO project root, after setting the private backend token:

```bash
.venv/bin/python scripts/verify_chart_intelligence_upstox.py
```

The command prints only instrument identity, counts, timestamps, status, and quality flags. It never prints the access token or candle prices and performs no writes.
