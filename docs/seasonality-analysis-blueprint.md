# Seasonality analysis blueprint

**Status:** approved planning record. No user-facing implementation is implied
by this document. Build the data-alignment work before finalising the
Seasonality workspace mock-up or its UI.

## User workflow

The Seasonality workspace is a research funnel, not a buy signal:

1. About fifteen days before a calendar month, review the next month and its
   following one-to-three-month seasonal window.
2. Filter the stored seasonal universe by evidence quality, not by one
   compulsory ten-year rule.
3. Exclude penny and non-tradeable stocks.
4. Review technical context, liquidity, delivery/volume participation and
   GCD-cycle context.
5. Send promising candidates to the Watchlist for monitoring. A trade still
   needs a separate, confirmed technical plan.

## Evidence policy

Years of history are a confidence label, never a hard exclusion by themselves:

- **Established:** ten or more completed same-calendar-month observations.
- **Usable:** six to nine observations.
- **Emerging:** three to five observations. These can remain candidates when
  return quality and continuity are strong.
- **Insufficient:** fewer than three observations. Show as observation only,
  not a ranked seasonal opportunity.

Rank evidence using the combination of average return, median return, positive
frequency, positive/negative year count, historical best/worst return,
volatility, and recent continuity. Do not rank using win rate alone.

## Master-data contracts to align before UI work

### 1. Seasonality history

- Master source: `india.monthly_returns`.
- Historical statistics include completed calendar months only.
- Every surface must expose the same `seasonality_history_through` date.
- The in-progress month may be shown as current progress, but must never alter
  historical average, median, win rate or sample count.

### 2. Delivery and participation

`india.prices` is the common NSE daily OHLCV and delivery-percent source used
today by Stock Profile, Market Maps, Research V2's delivery bridge and GCD.
The alignment work must produce one read-only **Delivery Snapshot** for every
symbol, with:

- `delivery_data_through` and explicit `READY` / `STALE` / `UNAVAILABLE`
  status.
- Latest delivery percentage; 5D, 15D and 20D averages.
- 5D/20D and 15D/20D ratios, plus a single delivery trend label.
- Latest volume, 20D average volume, volume ratio and turnover/liquidity.
- OBV trend and accumulation/distribution interpretation.

All displays must consume this snapshot rather than recalculate overlapping
windows independently. If price and delivery dates do not match, the snapshot
must be marked stale instead of displaying a misleading confirmation.

### 3. GCD-cycle context

GCD cycle history stays a separate evidence set. It must not modify a stock's
historical seasonal return, win rate or years.

The common row-level GCD fields are:

- Cycle state: `ACTIVE`, `UPCOMING`, or `NO CYCLE`.
- Cycle start date and review-window length.
- Historical cycle evidence / win rate where available.
- GCD data-through date.
- Pre-cycle delivery status: `BUILDING`, `NEUTRAL`, `FADING`, `WAIT`, or
  `UNAVAILABLE`, derived from the shared Delivery Snapshot.
- Daily and weekly technical alignment.

## Freshness rule for combined analysis

Every combined Seasonal Analysis row must carry four separately visible dates:

1. live price data through;
2. delivery data through;
3. completed seasonal history through; and
4. GCD Radar run through.

The row may be called **Research Ready** only when the data needed for its
labels is current and mutually aligned. A stale or unavailable item remains
visible with its reason; it does not silently receive a positive score.

## Future table structure (after alignment)

| Group | Fields |
| --- | --- |
| Stock | Symbol, company name, live price, daily change |
| Seasonal evidence | Average, median, win rate, years, best/worst return, volatility |
| Seasonal continuity | Recent years and next one-to-three-month seasonal window |
| Tradeability | Price/market-cap guard, turnover, volume quality, illiquidity warning |
| Technical confirmation | Monthly trend, weekly trend, daily structure, support-zone context |
| Participation | Shared delivery trend, delivery ratios, volume ratio, OBV, accumulation state |
| GCD | State, date, review window, cycle evidence, pre-cycle delivery, alignment |
| Workflow | Open Research, add to Watchlist, mark Monitor |

Use a compact table for filtering. Opening a row reveals an analysis drawer;
it must show the detailed evidence without making the table unreadable.

## Implementation order

1. Audit current Delivery, GCD and Seasonality outputs with the same sample
   symbols and record the present date/value differences.
2. Implement and test the shared Delivery Snapshot and migrate all Delivery
   displays to it.
3. Make GCD consume the shared snapshot for delivery/volume/OBV confirmation
   while preserving its independent historical-cycle calculations.
4. Verify values and freshness labels across Seasonality, Stock Profile,
   Delivery, GCD and Telegram for RELIANCE, DEEPINDS and ICIL.
5. Finalise the Seasonality main-tab mock-up from the table above.
6. Implement the approved UI and Watchlist hand-off together.
