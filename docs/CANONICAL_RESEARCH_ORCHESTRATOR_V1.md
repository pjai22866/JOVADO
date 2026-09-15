# JOVADO Canonical Research Orchestrator v1

Date: 2026-09-15  
Engine: `jovado-research-orchestrator-1.0.0`  
Schema: `jovado-research-report-v1`

## Purpose

The orchestrator composes one auditable Research report from one immutable canonical market
snapshot. It owns dependency order and lineage only. It does not fetch provider data, invent
missing context, calculate a strategy/setup, or authorize a trade.

`POST /api/v1/research-v2/report` accepts the canonical target snapshot plus optional provider
observations and returns one deterministic report ID. Every target-stock calculation uses the same
symbol, as-of timestamp, exchange-session date and M/1W/1D/1H/15m snapshot.

## Locked dependency order

1. Trend, RSI/Momentum, Velocity, Market Structure, Candle Formations, FVG and Volatility/Risk are
   calculated from the frozen snapshot.
2. Support/Resistance consumes that exact Market Structure report.
3. Liquidity consumes those exact Structure and Support/Resistance reports.
4. Order Blocks consume those exact Structure, FVG and Liquidity reports.
5. Candle Confirmation consumes those exact Formation, Structure, Level, Liquidity, FVG and Order
   Block reports.
6. Delivery/Volume consumes the same Market Structure report.

The response validates these report IDs before it can be returned. This prevents hidden
recalculation from mixing different snapshots or dependency versions.

## Optional context and honest missingness

Relative Strength, Market Regime, F&O, Seasonality and Corporate Events are calculated only when
their explicit raw inputs are supplied. Delivery volume can still be calculated from OHLCV when
official delivery observations are missing, but its section is marked partial. No optional value is
zero-filled or inferred.

Companion market, benchmark and VIX snapshots must have the target snapshot's exact as-of timestamp
and timezone. Exchange calendar and corporate-event observations must be supplied together. The
report exposes every section as `COMPLETE`, `PARTIAL`, `UNAVAILABLE` or `NOT_PROVIDED`, including a
reason and engine version.

## Trade boundary

The response contains a visible `TradeSetupGate` with state `LOCKED` and
`trade_authorization=false`. Entry, stop-loss, target, reward/risk and strategy eligibility remain
outside this orchestrator until the user's setup definitions and readiness contract are approved.

## Next integration boundary

The next backend layer may fetch/normalize symbol data and construct this request, but it must keep
live quote state separate from confirmed candle analytics. The Technical UI should then consume this
single response instead of calling individual engines. Theme, font and global color selection remain
a final presentation-stage change and do not affect this contract.
