# JOVADO Volatility & Risk Engine v1

Status: implemented as a clean-room calculation foundation on 2026-09-10.

Version: jovado-volatility-risk-1.0.0.

## Purpose and boundary

The engine measures confirmed price variability and evaluates the geometry of an explicitly
supplied trade scenario. It does not discover an entry, choose a support/resistance level, invent a
target, size an account position, approve a trade or place an order.

The later Setup Engine may pass its proposed entry, structural invalidation and objective into this
engine. That separation keeps level discovery, setup confirmation and risk arithmetic independently
auditable.

## Method references

- Wilder's True Range is the greatest of high-low, absolute high-previous-close and absolute
  low-previous-close. ATR smooths True Range and measures volatility rather than direction:
  <https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/average-true-range-atr-and-atrp>
- CME notes that a stop should sit at a logical level where the trade idea is invalidated and should
  not be placed where normal market movement can easily trigger it:
  <https://www.cmegroup.com/education/courses/trade-and-risk-management/proper-position-size.hideSubnav.educationIframe.html.html?hideAddThisExt=y&hideFooter=y&hideHeader=y&hideRightRail=y>
- CME separates the market's risk profile, stop distance and position quantity as distinct risk
  variables:
  <https://www.cmegroup.com/education/courses/things-to-know-before-trading-cme-futures/position-and-risk-management>
- FINRA warns that stop orders have special execution risks during volatile market conditions:
  <https://www.finra.org/rules-guidance/notices/16-19>

The references establish the measurement and risk-management principles. JOVADO's percentile,
range and ATR-distance boundaries are transparent versioned product rules.

## Confirmed timeframe assessment

The engine analyzes Monthly, Weekly, Daily, 1H and 15m independently from confirmed canonical
candles.

For each available timeframe it exposes:

- Wilder ATR(14);
- ATR as a percentage of the latest confirmed close, allowing price-scale comparison;
- sample standard deviation of the latest 20 close-to-close percentage returns, labelled
  realized_volatility_per_bar_pct and deliberately not annualized;
- current confirmed True Range and True Range divided by ATR;
- current range compared with the prior 20-range median;
- ATR-percent percentile versus prior ATR history;
- gap statistics;
- one-ATR price distance and the configured structural safety buffer.

ATR and realized volatility are non-directional. They must not be interpreted as bullish or
bearish.

## Short-history policy

Only 14 confirmed candles are required for the core ATR calculation. This lets a newly listed stock
produce useful Daily/1H/15m risk context even when Monthly or Weekly history does not yet exist.

History is labelled:

- fewer than 30 candles: MINIMAL;
- 30–59 candles: STANDARD;
- 60 or more candles: DEEP.

The relative volatility regime requires at least 20 prior valid ATR observations. Until then it is
HISTORY_LIMITED; the engine does not guess NORMAL.

## Volatility regime

The current ATR% is ranked against prior ATR% observations on the same timeframe:

- at or below the 20th percentile: COMPRESSED;
- above the 20th and below the 80th: NORMAL;
- 80th to below the 95th: ELEVATED;
- 95th percentile or above: EXTREME.

This is relative to the instrument and timeframe's own observed history, not one fixed rupee or
percentage threshold for every stock.

## Range expansion

The latest confirmed True Range is compared with the median of up to 20 prior True Ranges:

- below 0.60×: COMPRESSED;
- 0.60× through 1.50×: NORMAL;
- above 1.50× through 2.50×: EXPANDED;
- above 2.50×: SHOCK.

This state describes a candle's current expansion. It remains separate from the slower ATR-percent
regime.

## Gap risk

For up to 40 prior candle transitions the engine reports:

- latest signed open-versus-previous-close gap percentage;
- latest absolute gap in same-bar ATR units;
- median, 90th percentile and maximum absolute gap percentage;
- frequency of gaps at least 0.50 ATR;
- the exact number of raw gap observations and ATR-comparable observations.

Daily gaps represent overnight/session discontinuity. On higher or intraday timeframes the field is
more generally a bar-boundary gap and must retain its timeframe label.

Each historical gap is compared with the ATR available at that same candle, not today's ATR.

## Scenario risk evaluation

A RiskScenario contains:

- unique scenario ID;
- timeframe and LONG/SHORT direction;
- proposed entry;
- structural invalidation;
- optional objective;
- optional source level ID.

Geometry is validated: a Long invalidation must be below entry and its objective above entry; a
Short is the inverse.

The default protected stop adds a 0.25-ATR buffer beyond structural invalidation:

    Long buffered stop  = structural invalidation - 0.25 × ATR
    Short buffered stop = structural invalidation + 0.25 × ATR
    risk per unit        = |entry - buffered stop|
    risk ATR             = risk per unit / ATR
    reward-to-risk       = |objective - entry| / risk per unit

The buffer is visible data, not a hidden rule.

Stop distance is described as:

- below 0.75 ATR: TOO_TIGHT_FOR_NORMAL_NOISE;
- 0.75–2.00 ATR: WITHIN_CONFIGURED_RANGE;
- above 2.00–3.00 ATR: WIDE;
- above 3.00 ATR: EXTREME.

These states do not authorize or reject a trade. They tell the later Decision Orchestrator exactly
why a proposed stop may be vulnerable to ordinary movement or may require excessive distance.

If an objective is supplied, reward feasibility is shown as below 1R, between 1R and 2R, or at
least 2R. If none is supplied, the engine returns OBJECTIVE_NOT_SUPPLIED; it never fabricates a
target.

position_size_denominator equals risk per unit. A future account-policy module may calculate:

    quantity = permitted monetary risk / position_size_denominator

This engine intentionally has no account balance, risk percentage or automatic quantity.

## Developing/live candle

The forming candle creates only DevelopingVolatilityPulse:

- provisional True Range;
- provisional range in confirmed ATR units;
- provisional gap;
- completion ratio and observation time.

It is always decision_eligible=false and cannot alter confirmed ATR, regime, gap history or scenario
arithmetic. Refreshing the live chart can therefore show expansion as it develops without
pretending the candle has closed.

## API

POST /api/v1/research-v2/volatility-risk

Input: immutable canonical snapshot plus zero or more explicit risk scenarios.

Output: deterministic VolatilityRiskReport with five-timeframe evidence, optional scenario
assessments, SHA-256 report ID and trade_authorization=false.

## Verified cases

Automated tests cover gap-aware True Range and ATR, scale-normalized ATR%, realized variability,
relative extreme volatility, one-candle range shock, short-history degradation, insufficient ATR
warm-up, forming-candle isolation, Long and Short buffered stops, tight/normal/wide/extreme stop
distances, missing objectives, invalid geometry, unavailable timeframes, deterministic API output
and the clean-room import boundary.
