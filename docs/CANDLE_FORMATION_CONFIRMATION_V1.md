# JOVADO Candle Formation and Confirmation v1

Status: implemented clean-room calculation foundation on 2026-09-10.

## Purpose

This milestone separates two questions that must not be conflated:

1. **What did the confirmed candles form?**
2. **Does that formation have enough location and confirmation evidence to matter?**

`candle_formations.py` answers the first question from one timeframe at a time. It never imports
legacy/Quantora analysis, never fetches data, and never issues a trade. `candle_confirmation.py`
answers the second question by linking the raw formation to the already versioned JOVADO
structure, support/resistance, liquidity, FVG and Order Block reports.

## Method references and interpretation boundary

- CME Group's candlestick material was used for candle anatomy: body, range, upper/lower shadow
  and the directional information expressed by their relative size.
- TradingView's public candlestick-pattern catalogue was used as a coverage checklist, not as
  copied source code or a claim that a pattern is predictive.
- TradingView, Fidelity and Schwab material was used to preserve the distinction between a raw
  pattern, a confirmed close, context and RSI divergence.

References:

- <https://www.cmegroup.com/education/courses/technical-analysis/chart-types-candlestick-line-bar>
- <https://www.tradingview.com/support/folders/43000570503-learn-more-about-candlestick-patterns/>
- <https://www.tradingview.com/support/solutions/43000759289-how-to-read-chart-patterns/>
- <https://www.tradingview.com/support/solutions/43000589127-rsi-divergence-indicator/>
- <https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/learning-center/Idenitfying-Chart-Patterns.pdf>
- <https://www.schwab.com/learn/story/identifying-trend-reversals-with-rsi>

There is no universal institutional formula for many named candle patterns. JOVADO therefore
publishes its thresholds in an immutable configuration contract and treats every raw pattern as
descriptive evidence. A raw match is not promoted by an inherited label or a numeric score.

## Candle Formation Engine

Version: `jovado-candle-formations-1.0.0`.

Each Monthly, Weekly, Daily, 1H and 15m series is evaluated independently. Only
`confirmed_candles` enter the report. A developing candle may produce a separately labelled
preview pattern name, but its candle ID can never enter confirmed evidence.

### Anatomy

The engine records the latest confirmed candle's:

- direction;
- range and real body;
- upper/lower wick;
- body, wick and close-location ratios;
- ATR-normalized range after Wilder ATR warm-up;
- Doji, Small, Normal, Large or Wide Range body class.

All price-size classification is ratio or ATR based; there is no fixed rupee threshold.

### Pattern registry

The registry covers:

- single-candle geometry: Doji, Dragonfly/Gravestone Doji, Spinning Top, bullish/bearish
  Marubozu, Hammer/Hanging Man, Inverted Hammer/Shooting Star and long shadows;
- two-candle formations: bullish/bearish Engulfing, Harami/Harami Cross, Doji Star, Piercing
  Line, Dark Cloud Cover, On Neck, Tweezers, Inside/Outside Bar and rising/falling windows;
- three-candle formations: Morning/Evening Star and Doji Star, Three White Soldiers/Black
  Crows, Three Inside/Outside Up/Down, Abandoned Baby, Tri Star and Tasuki gaps;
- multi-candle formations: Rising/Falling Three Methods;
- compression: Mother Bar with consecutive inside bars, Nested Inside Bars, NR4/NR7,
  bullish/bearish Fakey and confirmed compression breakout;
- gap formations: rising/falling window and bullish/bearish Kicking.

When several names match the same final candle, every match remains auditable but one deterministic
`primary_pattern` is selected using specificity. The UI can show the primary name and disclose the
overlaps instead of rendering duplicate competing cards.

Strict inside bars have a lower high and higher low. Equality within the configured ATR tolerance
is retained as `BOUNDARY`, but a boundary match cannot qualify the preferred support-compression
setup.

## Candle Confirmation Engine

Version: `jovado-candle-confirmation-1.0.0`.

The first implemented composite is the user's preferred long-side formation:

`HTF_SUPPORT_MOTHER_BAR_COMPRESSION` / **Strong Support Compression**.

### Context and state machine

The engine inspects 1H and 15m compression formations against confirmed Monthly, Weekly and Daily
support. It returns one of:

`RAW → CONTEXT_ALIGNED → TRIGGER_PENDING → ACTIVATED → CONFIRMED`

or the terminal state `FAILED` / `EXPIRED`.

No state authorizes a trade in v1. `trade_authorization` and every evidence object's
`decision_eligible` remain false. The future setup/readiness engine must apply risk, room-to-next-
resistance, freshness and strategy gates before presenting an entry.

### Strong Support Compression requirements

The trigger-ready state requires all of the following:

1. A confirmed 1H/15m mother candle with range at least 1.25 Wilder ATR(14).
2. A strict sequence of at least two and at most six inside candles.
3. Overlap/proximity to an active Monthly/Weekly/Daily support zone.
4. Strong support evidence: HTF-major hierarchy, multi-timeframe confluence, a strong historical
   reaction or a wick-sweep reclaim.
5. A bullish rejection mother: close in the upper 40% and a meaningful lower wick or explicit
   support reclaim.
6. Confirmed regular bullish RSI divergence whose current price pivot aligns with the formation.

RSI divergence compares confirmed pivots only. Regular bullish divergence is a lower price low and
higher RSI low by the configured minimum delta. Hidden bullish and both bearish variants are also
recorded as evidence, but they do not satisfy this setup's regular-bullish requirement. RSI 40
reclaim is recorded separately and is not substituted for divergence.

### Activation and invalidation

- **Early activation:** confirmed close above the highest inside-bar high plus 0.05 ATR.
- **Strong confirmation:** confirmed close above the mother high plus 0.05 ATR.
- **Formation invalidation:** confirmed close below the mother low minus 0.05 ATR.
- **Structural invalidation:** the exact linked HTF support invalidation from the level engine.

A wick through either boundary is not silently treated as a confirmed close. A setup expires after
the approved activation window or when compression exceeds six inside bars. The report retains
exact mother, divergence, support and activation/invalidation candle identity and time.

### Linked evidence

The composite links, but does not double-count or rescore:

- same-window bullish liquidity sweeps;
- active bullish Order Blocks overlapping the mother range;
- active bullish FVGs overlapping the mother range;
- internal and external structure states;
- the primary and all overlapping HTF support zones.

The existing FVG, Order Block, liquidity, structure and support engines remain the single owners of
their respective definitions.

## API

- `POST /api/v1/research-v2/candle-formations`
- `POST /api/v1/research-v2/candle-confirmation`

Both endpoints accept the same immutable canonical snapshot used by the other Research v2 engines.
Dependency report IDs and snapshot IDs are validated so evidence from different runs cannot be
combined.

## Verification

The automated fixture suite covers raw overlap/primary selection, strict versus boundary inside
bars, exact Mother Bar identity, developing-candle isolation, five-timeframe independence,
confirmed RSI pivot timing, strong-support trigger-pending state, early versus strong close
activation, close-confirmed failure, mismatched dependency rejection, determinism, API shape,
absence of score/confidence and the clean-room import boundary.
