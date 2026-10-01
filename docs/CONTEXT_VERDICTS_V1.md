# Canonical Context Verdicts v1

Engine: `jovado-context-verdicts-1.0.0`

This presentation layer converts canonical Delivery/Volume and F&O reports into compact descriptive readings. It does not fetch data, recompute indicators, score a setup, or authorize a trade.

Every verdict exposes:

- the evidence status (`READY`, `STALE`, insufficient, or unavailable);
- the Daily confirmed-through date;
- a plain-language headline and summary;
- directional context, kept distinct from trend alignment;
- `CONFIRMS`, `CONTRADICTS`, `NEUTRAL`, or unavailable alignment against the canonical multi-timeframe trend;
- auditable supporting evidence; and
- `trade_authorization=false`.

Stale observations may retain their last-confirmed descriptive reading. The status and summary must identify it as last-confirmed context, so historical evidence can never sound live.

Delivery remains end-of-day participation evidence. F&O remains derivatives-positioning evidence. Price structure and the future approved setup contract remain the entry authority.
