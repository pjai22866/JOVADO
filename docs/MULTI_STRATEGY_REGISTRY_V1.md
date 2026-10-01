# JOVADO Multi-Strategy Registry v1

Date: 2026-09-21
Engine: `jovado-multi-strategy-registry-1.0.0`
Report schema: `jovado-research-report-v5`

## Purpose

The registry checks a stock for multiple recognized entry families across three independent
execution lanes. It keeps the user's preferred HTF-support pullback workflow, but it does not hide
other valid opportunities. It is deterministic, uses confirmed canonical candles, has no aggregate
score, and never authorizes or places an order.

## Timeframe lanes

| Lane | Trading horizon | Required context |
| --- | --- | --- |
| Daily | Swing | Monthly + Weekly |
| 1H | Short swing | Weekly + Daily |
| 15m | Intraday | Daily + 1H |

Each lane exposes its market regime, every family, a closest developing setup, a preferred ready
setup when one exists, pending confirmations, hard blockers and released Entry/SL/Target/R:R only
after every required gate passes. Conflicting ready Long and Short candidates suppress the preferred
trade instead of averaging the contradiction.

## Strategy families

1. Liquidity sweep pullback
2. EMA trend pullback
3. Breakout retest
4. Range rotation
5. Higher-timeframe reversal
6. Compression release
7. Opening-range retest
8. VWAP reclaim
9. Prior-period liquidity

Opening-range and VWAP logic are intentionally active only on the 15m intraday lane. They remain
visible as `UNAVAILABLE` on Daily and 1H so the UI never silently omits a strategy. Range rotation
requires a range regime; directional pullbacks require aligned trend context; all candidates use
explicit `PASS`, `WAIT`, `BLOCK`, and `UNAVAILABLE` gates.

## Selection rules

- A candidate must reach `ENTRY_READY` before price geometry is released.
- A lane with ready candidates in both directions is marked `conflict` and has no preferred setup.
- Family priority breaks ties deterministically; it is not a score.
- Across directionally consistent ready lanes, Daily is preferred over 1H and 1H over 15m.
- If nothing is ready, every lane still names its closest developing candidate and next required
  confirmation.

## UI

Technical Analyzer shows a three-column Daily / 1H / 15m setup desk. Each lane shows regime,
direction, state and the next confirmation, with all nine families available in an expandable audit.
Stock Research shows the best or closest candidate for each lane as a compact summary. Text labels
always accompany color, and an older already-running API produces a restart message rather than a
frontend crash.
