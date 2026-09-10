# JOVADO Seasonality Engine v1

Status: implemented as a clean-room calculation foundation on 2026-09-10.

Version: `jovado-seasonality-1.0.0`.

## Purpose and boundary

The Seasonality Engine turns explicit monthly-return history into a transparent 12-calendar-month
profile for one instrument. It is historical evidence, not a price forecast, entry signal, trade
recommendation or substitute for trend, structure, support, liquidity or candle confirmation.

The engine has no database or provider I/O. A separate adapter may read the imported
`india.monthly_returns` rows and map them into `SeasonalitySeries`. This clean-room module does not
import the inherited Quantora seasonality verdict, scanner score, Gann window, confidence label or
trade conclusion.

## Raw-data compatibility and return semantics

The useful legacy table contains only `symbol`, `year`, `month` and `ret_pct`. The legacy downloader
created `ret_pct` from the percentage change of monthly closes. Its compatible basis is therefore:

```text
PREVIOUS_MONTH_CLOSE_TO_MONTH_END_CLOSE
```

This is not the same as first-session open to last-session close. The contract also supports that
alternative explicitly as `FIRST_SESSION_OPEN_TO_MONTH_END_CLOSE`, but a series may use only one
declared basis. The adapter must not silently mix the two definitions.

`MonthlyReturnObservation` also carries finality, observation time, optional first/last session
dates and period coverage. A valid full month starts at the exchange's first trading session and
ends at its last trading session; those sessions need not fall on calendar day 1 or the calendar's
last numbered day. A first IPO/listing month may be marked `PARTIAL_LISTING_MONTH` and is excluded
from historical profiles.

The adjustment mode is explicit (`RAW`, `SPLIT_ADJUSTED`, `TOTAL_RETURN` or `UNKNOWN`). Consumers
must compare like with like rather than mixing adjustment regimes.

## Method references

- Heston and Sadka's original stock-return seasonality research examines whether a stock's return
  in a given calendar month contains information about that same calendar month in later years:
  <https://doi.org/10.1016/j.jfineco.2007.02.003>
- Their international follow-up documents the same-calendar-month framing across markets:
  <https://doi.org/10.1017/S0022109010000431>
- NIST defines mean and median as alternative measures of location and notes that the median is
  more robust when tails contain extreme values:
  <https://www.itl.nist.gov/div898/handbook/eda/section3/eda351.htm>
- NIST defines the interquartile range and the standard 1.5-IQR fences used to identify possible
  outliers:
  <https://www.itl.nist.gov/div898/handbook/prc/section1/prc16.htm>

These references establish the same-month comparison and descriptive statistics. JOVADO's minimum
sample and tendency/stability thresholds are explicit product rules, not universal market laws.

## Twelve calendar-month profiles

The report always returns January through December in calendar order. For every month it exposes:

- confirmed sample years and sample size;
- arithmetic mean and median return;
- sample standard deviation;
- lower quartile, upper quartile and IQR;
- positive, negative and flat counts and frequencies;
- average positive and average negative return;
- best and worst historical observations;
- mean and median over the most recent three observations;
- transparent tendency, stability and outlier-sensitivity states.

Missing months stay `INSUFFICIENT_DATA`; they are never zero-filled.

## Sample policy

The default sample tiers are:

- fewer than 5 observations: `INSUFFICIENT`;
- 5 to 7 observations: `PROVISIONAL`;
- 8 or more observations: `ESTABLISHED`.

Statistics remain visible for a small sample, but the engine will not label it positive, negative
or stable. This supports newly listed stocks without pretending that one or two years establish a
seasonal pattern.

## Tendency and stability rules

A confirmed month is positive above +0.10%, negative below -0.10% and otherwise flat.

With the minimum sample present:

- median at least +0.50% and positive frequency at least 60% produces `POSITIVE_TENDENCY`;
- median at most -0.50% and negative frequency at least 60% produces `NEGATIVE_TENDENCY`;
- every other combination produces `MIXED`.

This deliberately requires the robust median and repeat frequency to agree. A large one-off move
cannot create a tendency solely by lifting the mean.

Stability is kept separate:

- at least 70% dominant positive/negative frequency is `CONSISTENT`;
- if the latest three-observation median has a material direction opposite the full-history median,
  it is `RECENTLY_SHIFTED`;
- otherwise it is `VARIABLE`.

There is no composite score or confidence percentage.

## Outlier sensitivity

The engine uses the NIST/Tukey 1.5-IQR fences. It returns the exact outlier years. If outliers are
present and the mean-to-median gap is at least 1 percentage point, or their material directions
conflict, sensitivity is `MATERIAL`; otherwise it is `PRESENT`. This keeps an exceptional year from
being hidden inside an attractive average.

## Developing current month

The current month is never included in historical same-month statistics while it is forming.
A developing observation supplied in the raw series becomes `developing_preview`. If it is absent,
the engine may derive a preview from the canonical Monthly developing candle when adjustment modes
are compatible.

The preview includes the observed return, basis, time, completion ratio and, when available,
sessions elapsed/expected. It is always `decision_eligible=false` and cannot change the confirmed
historical profile. This matches the live-chart requirement: current Weekly/Monthly movement remains
visible without being mislabeled as a closed candle.

## Data-quality gates

The engine:

- rejects instrument-ID mismatch;
- excludes observations known only after the snapshot `as_of` time;
- excludes developing rows from historical statistics;
- excludes the current/future calendar period from history;
- excludes `PARTIAL_LISTING_MONTH` rows;
- flags legacy rows whose exact month coverage is unknown;
- preserves unavailable/stale reasons and does not convert missing data to zero.

Legacy adapters must mark a downloaded in-progress month `DEVELOPING`. The inherited downloader can
store a partial latest yfinance month in `monthly_returns`; blindly labeling that row confirmed
would create look-ahead/finality contamination.

## API

`POST /api/v1/research-v2/seasonality`

Input: `SeasonalityRequest` containing an immutable canonical market snapshot and explicit
`SeasonalitySeries`.

Output: deterministic `SeasonalityReport` with a SHA-256 report ID, current-month profile, all 12
profiles, optional developing preview, lineage, quality flags and `trade_authorization=false`.

## Verified cases

Automated tests cover positive, negative and mixed samples; sample tiers; exact mean/median/quartile
statistics; recent direction changes; Tukey outliers; partial-listing and future-row exclusions;
forming-month isolation; canonical live preview; non-calendar session boundaries; unavailable data;
instrument identity; deterministic API serialization and the clean-room import boundary.
