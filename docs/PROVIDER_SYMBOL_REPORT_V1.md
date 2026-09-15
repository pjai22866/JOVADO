# JOVADO provider-backed symbol report v1

Date: 2026-09-15  
Endpoint: `POST /api/v1/research-v2/symbol-report`

## What it does

The endpoint accepts one normalized NSE equity symbol, resolves its Upstox instrument key, acquires
closed M/1W/1D/1H/15m candle facts and converts them to the clean-room Research v2 contracts. It then
runs the canonical Research orchestrator. The inherited Chart Intelligence acquisition code is used
only as a provider transport/normalization boundary; none of its trend, verdict, level, setup or
scoring logic is executed.

The response includes the canonical report and every provider-attempt status. This lets the UI show
whether Upstox was ready or unavailable per timeframe instead of silently substituting data.

## Higher-timeframe finality

Weekly and Monthly candles are rebuilt from confirmed Daily candles. The current Weekly or Monthly
period is withheld from confirmed analysis until the verified NSE calendar says its final session
has closed. An internal missing-session gap excludes that aggregate. A legitimate first partial
listing period is retained and explicitly flagged, so recent IPOs can still degrade gracefully to
the timeframes that contain enough history.

Historical periods outside the currently verified calendar coverage remain visibly flagged. They
are aggregated from observed confirmed sessions and are not represented as calendar-verified.

## Deliberate boundaries

- The endpoint does not return or blend a live quote. Existing live quote and developing-candle
  endpoints remain separate display context.
- Delivery, benchmarks, breadth/VIX, F&O, seasonality and official corporate events are not
  fabricated when their raw inputs are absent. Their report sections remain partial or not provided.
- Trade Setup remains locked and `trade_authorization` remains false.
- The route currently requires the verified NSE calendar for the active year. If it is unavailable,
  the request fails visibly instead of falling back to weekday assumptions.

## Next step

Connect the Technical page to this one response and render section states before wiring individual
evidence details. Provider-backed supplemental context can then be attached to the same orchestration
request without changing the engine contracts. Theme, font and global colors remain deferred to the
final presentation pass.

## Credentialed validation

On 2026-09-15, a credential-safe read-only RELIANCE run returned a complete canonical candle
snapshot with 60 Monthly, 261 Weekly, 1,242 Daily, 389 Hourly and 494 15-minute confirmed candles.
All core technical sections completed. Delivery remained partial and the absent supplemental inputs
remained not provided. The market was identified as open; Trade Setup stayed locked and no token,
account value, order action or full report payload was logged.
