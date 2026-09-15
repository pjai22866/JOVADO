# JOVADO provider-backed symbol report v1

Date: 2026-09-15  
Endpoint: `POST /api/v1/research-v2/symbol-report`

## What it does

The endpoint accepts one normalized NSE equity symbol, resolves its Upstox instrument key, acquires
closed M/1W/1D/1H/15m candle facts and converts them to the clean-room Research v2 contracts. It then
runs the canonical Research orchestrator. The inherited Chart Intelligence acquisition code is used
only as a provider transport/normalization boundary; none of its trend, verdict, level, setup or
scoring logic is executed.

The response includes the canonical report, every provider-attempt status, and a chart-only OHLCV
projection of the exact same M/W/D/1H/15m snapshot. This lets the UI show whether Upstox was ready
or unavailable per timeframe instead of silently substituting data, and prevents the chart from
drifting onto a different database or candle history than the engines used.

Callers that only need a compact summary can send `include_charts: false`. The analysis and
provenance are unchanged, while the large OHLCV projection is omitted from that response.

## Higher-timeframe finality

Weekly and Monthly candles are rebuilt from confirmed Daily candles. The current Weekly or Monthly
period is withheld from confirmed analysis until the verified NSE calendar says its final session
has closed. An internal missing-session gap excludes that aggregate. A legitimate first partial
listing period is retained and explicitly flagged, so recent IPOs can still degrade gracefully to
the timeframes that contain enough history.

Historical periods outside the currently verified calendar coverage remain visibly flagged. They
are aggregated from observed confirmed sessions and are not represented as calendar-verified.

## Deliberate boundaries

- The endpoint does not return or blend a live quote. A developing candle may appear in the chart
  projection as visibly non-decision context, but confirmed engine verdicts remain based only on
  closed candles.
- Delivery, benchmarks, breadth/VIX, F&O, seasonality and official corporate events are not
  fabricated when their raw inputs are absent. Their report sections remain partial or not provided.
- Trade Setup remains locked and `trade_authorization` remains false.
- The route currently requires the verified NSE calendar for the active year. If it is unavailable,
  the request fails visibly instead of falling back to weekday assumptions.

## Next step

Attach provider-backed supplemental context (Delivery, benchmarks, breadth/VIX, F&O, seasonality
and official corporate events) to this same orchestration request without changing the engine
contracts. Theme, font and global colors remain deferred to the final presentation pass.

## Credentialed validation

On 2026-09-15, a credential-safe read-only RELIANCE run returned a complete canonical candle
snapshot with 60 Monthly, 261 Weekly, 1,242 Daily, 389 Hourly and 494 15-minute confirmed candles.
All core technical sections completed. Delivery remained partial and the absent supplemental inputs
remained not provided. The market was identified as open; Trade Setup stayed locked and no token,
account value, order action or full report payload was logged.
