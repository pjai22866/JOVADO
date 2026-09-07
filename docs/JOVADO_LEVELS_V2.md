# JOVADO support/resistance v2

## Purpose

`jovado-levels-2.2.0` fixes the distance bias in v1 and adds an auditable trade map for every timeframe. A nearby intraday line can no longer silently stand in for a major weekly/monthly obstacle. The API and UI expose five distinct concepts:

1. current zone under test;
2. nearest tactical support and resistance;
3. next distinct major structural support and resistance; and
4. per-timeframe multi-window level ladders for M, W, D, 1H and 15m.
5. separate per-level quality and per-timeframe trade-readiness decisions.

All inputs are closed Upstox candles. The copied Quantora logic remains available as parity evidence and was not edited.

## Classification rules

- Confluence zones still use confirmed fractal swings, reaction quality, timeframe weight, recency, volume, order-block overlap and break penalties.
- Wider external swings distinguish major daily structure from ordinary internal swings.
- A zone is assigned by its full band: above, below or actively testing. It does not flip merely because price crossed the centroid while still inside the band.
- `TACTICAL` means the nearest usable closed-candle reaction zone.
- `MAJOR` requires monthly, weekly or external-daily evidence and is selected as the next distinct structural zone beyond the tactical zone.
- Multi-window extremes use separate lookback sets and clustering tolerances for each timeframe, matching the legacy TAOS study rather than forcing one lookback on every chart.
- A fresh rolling extreme is displayed as `DEVELOPING`; it is not promoted to major structure until the required later candles close.
- Market mode is one of `RANGE`, `TREND`, `BREAKOUT` or `PRICE_DISCOVERY`.
- In breakout/price-discovery mode, +1/+2/+3 daily ATR prices are `VOLATILITY_PROJECTION` references with `is_resistance=false`.

## Per-level quality

Support and resistance are scored independently on each timeframe. The score is recalculated only when that timeframe receives a new closed candle; live ticks never move it. The seven auditable components total 100 points:

- market structure: 25;
- other-timeframe confluence: 20;
- closed-candle reactions: 20;
- volume confirmation: 10;
- freshness/test count: 10;
- confirmed history: 10; and
- ATR/zone-width context: 5.

Lifecycle is shown separately as `FRESH`, `TESTED`, `WEAKENING` or `BROKEN`. A timeframe rolling extreme is not guessed to be a role flip; role flips are labelled only by the mixed-swing structural engine that retains both sides of the evidence.

## Trade readiness

Level quality never releases an entry by itself. Each timeframe exposes its valid buying zone, resistance zone, ATR-buffered invalidation, bullish acceptance threshold, relative-volume result, risk:reward and current action.

- Support is invalid only after the relevant timeframe closes below the zone by a `0.15 ATR` buffer.
- Resistance becomes a breakout candidate only after the relevant timeframe closes above the zone by a `0.15 ATR` buffer.
- A candidate still requires a successful retest or a valid bullish reaction, relative volume of at least `1.2x`, trend agreement and minimum `1:2` risk:reward.
- Until the required gates pass, entry, stop and target remain locked and the result is `WATCH ONLY` or `NOT RECOMMENDED`.

## Live validation snapshot

Verified from the Upstox NSE equity catalogue and closed candles through Friday, 4 September 2026.

| Symbol | Spot | Mode | Tactical support | Next major support | Tactical resistance | Next major resistance |
| --- | ---: | --- | --- | --- | --- | --- |
| `RADHIKAJWE` | ₹83.16 | BREAKOUT | ₹81.79–₹82.74 | ₹79.72–₹81.38 | ₹83.45–₹84.40 | ₹91.95–₹93.03 |
| `DEEPINDS` | ₹786.45 | PRICE_DISCOVERY | ₹715.46–₹725.20 | ₹620.56–₹630.30 | ₹788.83–₹798.57 (developing) | None confirmed |
| `PRABHA` | ₹230.60 | TREND | ₹222.80–₹226.96 | ₹205.35–₹209.83 | ₹232.32–₹236.48 | ₹313.82–₹317.98 |

DEEPINDS is the critical regression case. The nearby ₹788.83–₹798.57 band is retained as a developing tactical test, but it is not called major resistance. With no confirmed historical major resistance overhead, the separate planning projections are ₹827.02, ₹867.59 and ₹908.15.

## UI semantics

- All validated timeframe layers are on when the chart opens.
- `Focus` shows only the current/tactical/major confluence map.
- `All` shows the timeframe ladders and collapses overlapping prices into one labelled confluence line.
- `Off` removes automatic level layers; `Plain` also removes the remaining indicators.
- M is violet, W amber, D cyan, 1H blue and 15m slate.
- Support is solid, resistance dashed and developing structure dotted, so meaning never depends on colour alone.
- The permanent Timeframe Trade Map is the single decision surface; selecting a row updates the execution cards and chart together.
- Complete structural history stays available through `Chart → Levels → All`, without a duplicate decision box.

## Market playbook and order blocks

`jovado-market-playbook-1.1.0` adds a separate execution context without duplicating the support/resistance decision cards:

- `breakout_origin` identifies the bullish order block associated with the most recent confirmed BOS/CHoCH on the selected timeframe;
- `breakout_retest_zone` is the primary near-price breakout/retest decision band;
- `retest_demand` is a separate nearby continuation block and is actionable only when its distance is at most `3 ATR` on the selected timeframe;
- `deep_htf_demand` preserves the nearest distinct higher-timeframe structural support without presenting it as a current retest entry;
- `nearest_htf_supply` prefers the nearest active higher-timeframe supply order block above price;
- each order block exposes its origin and structure-confirmation timestamps, lifecycle (`FRESH`, `RETESTED`, `INVALIDATED`), retest count, first reaction edge, 50% decision level and ATR-buffered close invalidation;
- invalidated order blocks are excluded from entry and rejection planning;
- the breakout lifecycle is explicit: `CANDIDATE` → `ACCEPTED` → `RETEST_HELD` → `ENTRY_READY`; a close back below the zone becomes `FAILED_ACCEPTANCE`;
- a breakout does not release an entry by itself: the UI explicitly requires acceptance, retest, lower-timeframe bullish evidence and volume expansion.

Liquidity sweeps now preserve the sweep candle, exact sweep and confirmation timestamps, exact invalidation timestamp, penetration, pool type and lifecycle. The chart marks sweep, confirmation and invalidation events and can jump directly to the sweep candle.

## Live market monitor

- The lightweight quote endpoint uses Upstox Market Quote V3 and never returns credentials to the browser.
- Chart Intelligence now resolves the fresh OAuth token saved by the Upstox login flow before falling back to a manually configured token, so the header and live-price monitor cannot disagree about the active connection.
- A valid token polls LTP every five seconds. Expired, missing and temporarily unavailable provider states are shown explicitly and back off to one minute.
- LTP is labelled as a live preview. Level quality, breakout phase and trade readiness continue to use confirmed closed candles only.
- The selected symbol's Action Board shows a compact `LIVE · price · day change` ticker beside the symbol, using the same quote stream as the detailed monitor.
- During the NSE session, the UI shows a countdown to the next 15-minute close and automatically recalculates the full five-timeframe analysis five seconds after that close.
- The saved token currently reports `TOKEN_INVALID` for live quotes; the UI keeps closed-candle analysis available and provides a direct renewal action.

## Verification

- Backend: 62 tests pass, including score-component, ATR-invalidation, volume-gate, fresh-extreme, confirmed-major, tactical-vs-major, order-block lifecycle, breakout-phase order, near-vs-deep demand separation, OAuth-token preference, safe quote states and exact liquidity-date regressions.
- Frontend: ESLint, TypeScript and Next.js production build pass.
- Browser: RADHIKAJWE live analysis renders five independent timeframe plans; selecting 1H updates the execution cards, closed-candle timestamp, indicator panel and chart together. Desktop and 375px mobile layouts were checked.

These levels are decision-support evidence, not an automatic order or a guarantee. A candle close, reaction/acceptance state and risk plan remain required.
