# Upstox setup for Chart Intelligence

Status: credential-safe adapter foundation implemented. A guarded RELIANCE 15m/1H sample passed on 2026-09-04; see [`UPSTOX_VALIDATION_2026-09-04.md`](UPSTOX_VALIDATION_2026-09-04.md). Live application acquisition remains disabled while broader calendar, identity, freshness, and Daily+ semantics are incomplete.

## Configure the daily token

1. Create `backend/.env` from `backend/.env.example` if it does not already exist.
2. Keep the existing API key, API secret, and redirect URI values backend-only.
3. After generating the daily Upstox token, set it locally as:

   ```dotenv
   UPSTOX_ACCESS_TOKEN=your-generated-token
   ```

4. Never place the token in `frontend/.env*`, any `NEXT_PUBLIC_*` variable, source code, screenshots, logs, documentation, or chat.
5. Do not commit `backend/.env`. The root ignore rules already exclude it.

The Chart Intelligence config endpoint only reports `configured_unverified`; it never returns or logs the token. Token presence does not claim provider connectivity or valid market data.

## What the adapter currently does

- Supports Upstox V3 historical candles for 15m and 1H behind the provider-neutral adapter protocol.
- Resolves the stable JOVADO instrument reference to an Upstox instrument key through an injected resolver.
- Converts prices to decimals and keeps Upstox as explicit lineage.
- Sorts and deduplicates candles and drops any interval whose close time is after the frozen `as_of` boundary.
- Converts missing token, missing instrument mapping, transport failure, HTTP failure, invalid payload, and empty closed series into safe unavailable states.
- Never opens an HTTP connection during import or configuration inspection.

The read-only live analysis path now acquires Daily candles from Upstox and derives completed Weekly and Monthly candles from that observed Daily series. Incomplete current periods are excluded. Upstox corporate-action adjustment semantics remain unverified and are retained as an explicit lineage flag; Quantora/PostgreSQL is still the intended primary Daily+ web source after reconciliation.

## Important legacy boundary

The inherited Quantora OAuth route stores tokens in the `india.upstox_tokens` table as plaintext. The new Chart Intelligence adapter does not read that table. Continue using the environment token for this new path until encrypted token storage and OAuth state validation are implemented and tested.

## Before live enablement

- Continue golden-fixture validation across holidays, corporate actions, 15m/1H session boundaries, and multiple NSE symbols.
- Confirm instrument identity using ISIN/provider mappings rather than symbol text alone.
- Compare duplicates, gaps, volume, and latest closed candle against a known broker chart.
- Approve staleness limits and market-session/holiday behavior.
- Capture sanitized fixtures without tokens or account data.
- Wire a database-backed instrument resolver and explicit acquisition endpoint only after those checks pass.
