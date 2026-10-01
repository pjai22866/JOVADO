# JOVADO HTF Sweep Pullback Setup v1

Date: 2026-09-21
Engine: `jovado-setup-htf-sweep-pullback-1.0.0`
Strategy: `HTF_SUPPORT_1H_SWEEP_15M_RETEST`

## Purpose

This is JOVADO's first user-approved setup engine. It is a deterministic decision layer over the
canonical Research v2 reports; it neither fetches market data nor places an order. It implements the
preferred pullback workflow without an aggregate score.

## Hard-gated sequence

1. Confirmed 1H and 15m candles, confirmed spot, and positive 1H ATR must be available.
2. Monthly, Weekly, or Daily trend must provide a healthy bullish context.
3. Price must be testing an active higher-timeframe support zone with non-tactical or independent
   reaction/confluence evidence.
4. A confirmed 1H sell-side liquidity sweep must reclaim the linked support/liquidity boundary.
5. Preferred entry: a later bullish 15m candle retests that reclaimed boundary and closes above it.
6. Fallback entry: a later bullish 15m candle closes above the 1H trigger high.
7. Entry must not exceed the 1H trigger high by more than `0.30 × 1H ATR`.
8. Structural stop is `1H sweep extreme − 0.25 × 1H ATR`.
9. The nearest active resistance above entry is the conservative objective and must provide at
   least `1:2` reward-to-risk.
10. Without a valid 15m trigger, the setup expires after two subsequent confirmed 1H candles.

Every rule emits `PASS`, `WAIT`, `BLOCK`, or `UNAVAILABLE`. Known official event risk can veto a
setup. Missing official-event coverage stays visible and is never misrepresented as proof that no
event exists.

## States

- `UNAVAILABLE`: prerequisite confirmed data is absent.
- `WATCH`: valid context may exist, but price is not at selected HTF support.
- `ARMED`: price is at support; the 1H sweep/reclaim is pending.
- `TRIGGER_PENDING`: 1H sweep/reclaim is confirmed; the 15m entry is pending.
- `ENTRY_READY`: all required gates pass and Entry/SL/Target/R:R are released.
- `BLOCKED`: a hard rule rejects the candidate.
- `INVALIDATED`: a confirmed 1H close crosses the setup invalidation threshold.
- `EXPIRED`: no valid 15m entry appears inside the two-1H-candle window.

`entry_ready=true` is analytical guidance only. `trade_authorization` remains permanently `false`;
JOVADO does not submit an order.

## UI wiring

The Trend Analyzer renders the full state, entry geometry, and every gate. The main Stock Research
page renders a compact HTF support, trigger, Entry, SL, Target, and R:R summary. Locked values stay
hidden until the engine reaches `ENTRY_READY`.
