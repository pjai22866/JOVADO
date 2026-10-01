# JOVADO F&O Context Engine v1

Status: implemented as a clean-room calculation foundation on 2026-09-10.

Version: `jovado-fno-context-1.1.0`.

## Purpose and boundary

The F&O Context Engine converts explicitly supplied raw futures and option observations into
auditable derivatives evidence for an underlying stock or index. It does not fetch provider data,
place orders, select an option strategy, alter cash-market support/resistance or authorize a trade.

The raw field contract is compatible with the useful semantics already present in JOVADO's imported
`india.fo_oi` data: date, symbol/underlying, instrument kind, expiry, strike, option type, OI, change
in OI, volume and close. The new engine does not import or reuse the inherited Quantora F&O verdict,
PCR labels, rollover grades, max-pain prediction or trade conclusions.

## Method references

- NSE defines open interest as derivative contracts not yet offset, closed, delivered or exercised:
  <https://archives.nseindia.com/global/content/regulations/NSEFOregulations.pdf>
- CME distinguishes OI, the number of outstanding contracts, from volume, the number of contracts
  traded, and describes OI as trend-strength/activity context:
  <https://www.cmegroup.com/education/lessons/open-interest>
- NSE publishes separate underlying, instrument, expiry, strike and CE/PE contract identifiers and
  the active trading cycles for index and individual-security derivatives:
  <https://www.nseindia.com/static/products-services/equity-derivatives-contract-specifications>
- Upstox's OI API returns aggregate Call/Put OI and per-strike OI for an explicit underlying, expiry
  and date:
  <https://upstox.com/developer/api-documentation/get-oi/>
- Upstox's PCR API requires the same explicit underlying, expiry and date, and exposes separate
  intraday buckets:
  <https://upstox.com/developer/api-documentation/get-pcr/>
- Upstox Full Market Quotes exposes current and previous OI separately for F&O instruments:
  <https://upstox.com/developer/api-documentation/get-full-market-quote-v3/>
- Upstox Option Greeks provides last price, IV, Greeks, volume and OI per option contract:
  <https://upstox.com/developer/api-documentation/option-greek/>

The references establish contract and field semantics. JOVADO's noise thresholds, lifecycle states,
roll-window policy and evidence names are explicit versioned product rules.

## Eligibility and availability

`FnoRawSeries` distinguishes:

- `ELIGIBLE`: the underlying is in the current derivatives universe;
- `NOT_ELIGIBLE`: absence of F&O data is expected and not an error;
- `UNKNOWN`: eligibility has not been verified.

This is independent from data status. An eligible stock may still have `STALE`, `UNAVAILABLE` or
`INSUFFICIENT_DATA` observations. The engine never treats these cases as equivalent.

The raw series records provider and retrieval time. Every contract/date/state observation is unique
and time-sorted. Expired contracts are not used as current context.

## Futures context

### Same-contract buildup

The latest front-expiry confirmed contract is compared only with the previous confirmed observation
of the exact same `contract_id` and expiry:

```text
price change % = current futures price / previous same-contract price - 1
OI change % = (current OI - previous same-contract OI) / previous same-contract OI
```

JOVADO v1 requires an absolute 0.25% price change and 2% OI change before issuing a four-way label:

- price up, OI up: `LONG_BUILDUP`;
- price down, OI up: `SHORT_BUILDUP`;
- price up, OI down: `SHORT_COVERING`;
- price down, OI down: `LONG_UNWINDING`.

Both changes below threshold produce `NO_MATERIAL_CHANGE`; only one material leg produces `MIXED`.
Missing same-contract history is insufficient data. The engine never compares the new front month
with a different prior expiry.

### Basis

```text
basis % = (futures price / spot price - 1) * 100
```

Above +0.05% is `PREMIUM`, below -0.05% is `DISCOUNT`, otherwise `FLAT`. This is observed basis, not
an assumption about fair value or a directional signal.

### Rollover

The engine reports the exact next-series share:

```text
next-series OI share = next-expiry OI / (front OI + next-expiry OI) * 100
```

It does not translate this percentage into a strong/weak conviction grade. Outside the final seven
calendar days it is `NOT_IN_ROLLOVER_WINDOW`. Inside the window:

- front OI down and next OI up: `MIGRATING_TO_NEXT`;
- both up: `BUILDING_BOTH`;
- both down: `UNWINDING_BOTH`;
- otherwise: `MIXED`.

Both expiries require their own previous confirmed OI. This separates genuine series migration from
simultaneous position creation or liquidation.

## Options context

The engine selects the nearest active expiry on the latest confirmed date and requires both Call and
Put observations.

It reports:

- total Call and Put OI;
- OI PCR = total Put OI / total Call OI;
- Call and Put traded volume plus Volume PCR when every row contains volume;
- positive Call/Put OI additions and their ratio, based on exact same-contract prior observations;
- top OI concentration strikes and top positive-OI-addition strikes for each side;
- each concentration's share of its side and distance from spot;
- closest-to-spot ATM strike and mean available Call/Put IV at that strike;
- max-pain OI-distribution statistic.

PCR is returned as a raw ratio. V1 does not label a fixed PCR value bullish or bearish because
underlyings and expiries have different distributions. Missing volume is not zero-filled.

Option concentrations are not promoted to cash-market support/resistance. A later setup module may
compare them with independently validated structural levels, but the F&O engine itself makes no such
claim.

### Max pain boundary

For every observed strike, v1 calculates aggregate Call and Put intrinsic payout at hypothetical
settlement and returns the strike with the minimum total. It is always
`decision_eligible=false` and explicitly labelled neither a target nor a trigger.

## Developing/live data

Developing futures and option-chain rows create a separate live pulse:

- front-futures price/OI change versus the confirmed contract;
- provisional four-way positioning;
- current Call/Put OI and raw PCR.

Every pulse is `decision_eligible=false`. It cannot overwrite confirmed EOD buildup, rollover,
option concentration or max-pain evidence.

## API

`POST /api/v1/research-v2/fno-context`

The request contains the canonical underlying snapshot and provider-normalized `FnoRawSeries`. The
response preserves snapshot identity, eligibility, provider, retrieval time, futures/options status,
quality flags and always sets `trade_authorization=false`.

## Deferred boundary

FII/DII cash and participant-category derivative positions are not inferred from contract OI. They
need a separate participant-flow input contract because market-wide institutional categories cannot
be attributed to one stock from OI alone.

IV percentile, skew and term structure also need reliable historical/expiry-normalized IV series.
V1 exposes exact ATM IV only and does not call options cheap or expensive without that history.

## Verification

Fixtures cover all four price/OI states, material-noise boundaries, same-contract identity, basis,
genuine next-series migration, outside-window rollover handling, raw OI/Volume PCR, positive OI-
addition PCR, option concentrations, ATM IV, max-pain non-actionability, null-volume preservation,
eligibility versus stale-data distinction, underlying identity, developing-pulse isolation,
deterministic API output, absence of score/confidence and the clean-room import boundary.
