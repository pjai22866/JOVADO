# JOVADO Multi-Timeframe Context v1

Engine: `jovado-multi-timeframe-context-1.0.0`

## Purpose

This engine converts the existing canonical Research reports into a consistent M → W → D → 1H →
15m context matrix. It does not calculate a weighted score, fetch provider data, create an order,
or authorize a trade.

Each timeframe returns one of four research states:

- `FAVOURABLE`: every core gate has confirmed alignment;
- `WAIT_FOR_CONFIRMATION`: usable context exists but at least one core confirmation is pending;
- `AVOID`: at least one hard blocker is present; and
- `INSUFFICIENT_DATA`: the timeframe lacks the minimum confirmed inputs.

The result keeps `trade_authorization=false`. `FAVOURABLE` describes evidence alignment only; the
future user-approved Setup Engine remains responsible for entry, stop-loss, target, and order rules.

## Non-scored gate order

1. Direction
2. Market structure
3. Level location, including higher/equal-timeframe support or resistance
4. RSI/momentum and velocity
5. Confirmed candle/liquidity trigger context
6. Delivery and F&O participation
7. Relative strength and market regime
8. Completed-month seasonality
9. Volatility and official corporate-event risk

A blocking gate cannot be offset by several passing indicators. Missing optional evidence is shown
as unavailable, never converted to zero or neutral data. Developing candles remain preview-only.

## Method references

The rule hierarchy follows these public educational references:

- CMT Association describes monthly context as the broad view, weekly as sustainability context,
  and Daily as tactical entry/exit context in its multi-timeframe risk-management material.
- Fidelity describes support/resistance as supply-demand areas and notes that a broken level may
  reverse its role.
- Fidelity's Volume Oscillator guide treats expanding volume as confirmation of a support or
  resistance break rather than an independent price authority.
- Fidelity's technical-analysis overview warns that indicators can conflict and that technical
  analysis is probability-based, not predictive.

References:

- https://cmtassociation.org/chartadvisor/integrating-timeframes-for-smarter-risk-management/
- https://www.fidelity.com/learning-center/trading-investing/technical-analysis/support-and-resistance
- https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/volume-oscillator
- https://www.fidelity.com/learning-center/trading-investing/technical-analysis/what-is-technical-analysis
