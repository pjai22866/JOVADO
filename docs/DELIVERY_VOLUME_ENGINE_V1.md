# JOVADO Delivery and Volume Context Engine v1

Status: implemented clean-room calculation foundation on 2026-09-10.

Version: `jovado-delivery-volume-1.1.0`.

## Purpose and boundary

This engine supplies auditable participation evidence to later setup modules. It does not label
delivery as institutional activity, does not issue BUY/SELL, and does not blend its outputs into a
numeric score or confidence percentage.

NSE defines delivery percentage as shares deliverable divided by total shares traded. JOVADO keeps
that exchange meaning. High delivery therefore means a larger share of traded quantity resulted in
delivery; it does not reveal the identity, intent or future action of the participants.

The engine is clean-room and calculation-only. It accepts an immutable canonical M/W/D/1H/15m
snapshot plus an optional, explicitly supplied confirmed Daily delivery series. It performs no
database or provider I/O and imports no inherited Quantora analyzer.

## Method references

- NSE settlement/report fields for traded quantity, deliverable quantity and delivery percentage:
  <https://www.nseindia.com/all-reports-derivatives>
- NSE Market Pulse example of deliverable quantity as a percentage of traded quantity:
  <https://nsearchives.nseindia.com/web/sites/default/files/inline-files/Market%20Pulse_November%202024_FINAL_3.pdf>
- Fidelity Average Volume definition and price/volume confirmation boundary:
  <https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/average-volume>
- Fidelity On Balance Volume definition and divergence interpretation:
  <https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/OBV>
- Fidelity Accumulation/Distribution Line definition:
  <https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/accumulation-distribution>
- Fidelity Chaikin Money Flow definition and standard 21-period formula:
  <https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/cmf>
- CME pattern-confirmation discussion noting that expanding volume can add evidence but patterns are
  not absolute rules:
  <https://www.cmegroup.com/education/courses/technical-analysis/technical-patterns-reversals>

The references define fields and standard indicators. JOVADO's relative thresholds and descriptive
states are explicit, versioned product rules rather than a claim that one threshold is universal.

## Inputs

### Canonical candles

Each timeframe uses confirmed OHLCV candles only. Missing volume is not converted to zero. A
developing candle may create a separately labelled raw-volume preview, but it cannot change a
confirmed activity, flow or divergence state.

### Daily delivery observations

Each observation contains:

- exact canonical Daily candle ID and trading date;
- confirmation timestamp;
- total traded quantity;
- optional actual deliverable quantity;
- exchange delivery percentage;
- provider identity.

The series must be unique and date-sorted. The engine checks instrument identity, snapshot as-of,
Daily candle alignment, traded-quantity agreement and the consistency of supplied deliverable
quantity with delivery percentage. Mismatches remain visible as quality flags.

If delivery is missing, volume analysis remains available and the delivery section returns
`UNAVAILABLE`; missing values are never treated as zero delivery.

## Timeframe volume context

Volume is calculated independently for Monthly, Weekly, Daily, 1H and 15m.

### Relative volume

```text
prior_average_volume = mean(previous 20 confirmed bars)
relative_volume = current confirmed volume / prior_average_volume
```

The current bar is intentionally excluded from its own baseline. With fewer than 20 prior bars but
at least five, the output is `PROVISIONAL`; this allows new listings to produce honest limited-
history evidence without pretending they have a mature baseline.

Versioned activity states:

- `< 0.70`: `DRY`
- `0.70 .. < 0.90`: `BELOW_NORMAL`
- `0.90 .. < 1.30`: `NORMAL`
- `1.30 .. < 2.00`: `EXPANDING`
- `>= 2.00`: `SPIKE`

The engine also compares the recent five-bar average with the prior fifteen-bar average and returns
`RISING`, `STABLE`, `FALLING` or `UNAVAILABLE` when history is insufficient. Consecutive dry-up bars
are separately recorded.

### Standard volume-flow evidence

- OBV adds confirmed volume on a higher close, subtracts it on a lower close and holds on an equal
  close.
- The Accumulation/Distribution Line weights volume by where the close falls inside the bar's
  high-low range.
- CMF(21) is the 21-bar sum of money-flow volume divided by the 21-bar sum of volume.

Absolute cumulative OBV/A-D values are not ranked across securities. JOVADO records their direction
and compares their values only within the same symbol/timeframe.

Confirmed price-versus-OBV and price-versus-A/D divergences reuse exact JOVADO Internal/External
swing IDs. A bullish divergence requires a confirmed lower price swing low and higher flow value;
the bearish mirror requires a confirmed higher price swing high and lower flow value. A developing
swing cannot produce a divergence.

## Delivery context

The current Daily delivery percentage is compared with the volume-weighted delivery percentage of
the previous 20 aligned sessions:

```text
period_delivery_pct = sum(deliverable quantity) / sum(traded quantity) * 100
relative_delivery = current delivery pct / prior period delivery pct
```

The same quantity-weighted calculation is used for recent-five versus prior-fifteen delivery trend
and for confirmed/developing Weekly and Monthly aggregates. Percentages are never averaged without
their traded-quantity weights.

Developing Weekly/Monthly aggregates remain `decision_eligible=false`; they describe the completed
Daily sessions inside the open period but cannot masquerade as the final period delivery result.

## Participation descriptions

The latest aligned Daily candle may produce one descriptive state:

- `ACCUMULATION_EVIDENCE`: price advanced, delivery is at least 1.20× its own baseline and confirmed
  volume is expanding/spiking.
- `DISTRIBUTION_EVIDENCE`: the exact bearish price mirror.
- `ABSORPTION_EVIDENCE`: elevated delivery and expanding volume with price progress limited to
  0.25 ATR.
- `TURNOVER_WITHOUT_DELIVERY`: expanding volume with delivery at or below 0.80× its own baseline.
- `DELIVERY_WITHOUT_VOLUME_EXPANSION`: elevated delivery without confirmed volume expansion.
- `NEUTRAL`: none of the explicit conditions occurred.

These names describe observed price/volume/delivery relationships. They are context inputs, not
proof of institutional behaviour and not trade permission.

## API

`POST /api/v1/research-v2/delivery-volume`

Request body:

- `snapshot`: canonical market snapshot;
- `delivery`: optional confirmed Daily delivery series.

The response references the canonical snapshot and structure report IDs and always sets
`trade_authorization=false`.

## Deferred boundary

An exchange-quality Volume Profile needs reliable lower-timeframe allocation within each price
range. V1 does not spread a Daily candle's total volume uniformly across invented price bins. The
existing legacy visualization can remain available for parity; a new Volume Profile contract should
be designed separately using actual intraday bars before it becomes JOVADO decision evidence.

## Verification

Fixtures cover current-bar baseline exclusion, activity boundaries, limited-history IPO behaviour,
developing-candle isolation, missing-volume handling, exact quantity-weighted delivery, confirmed
price/OBV divergence, accumulation/distribution mirrors, turnover without delivery, missing delivery
degradation, quantity/percentage quality flags, deterministic API output, absence of score/confidence
and the clean-room import boundary.
