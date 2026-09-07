# RELIANCE Chart Intelligence report — 2026-09-04

Status: live advanced analysis from read-only Upstox closed candles. This is market analysis, not an order or personalized investment advice.

## Result

System action: `WAIT` (`PARTIAL`).

The advanced top-down result is `PULLBACK_WATCH`: Weekly is bearish while Monthly is transitional; Daily legacy structure is bearish and at resistance; 1H reports a raw breakout watch that opposes the higher-timeframe bias. No legacy setup passed every mandatory rule, so entry, stop, target and R:R remain unreleased.

## JOVADO professional decision zones

The independent `jovado-levels-1.0.0` engine separates historical strength from present-price usefulness:

- Current price: ₹1,322, classified `BETWEEN_LEVELS`.
- Practical buy/reaction area: ₹1,302.00–₹1,311.60, 66/100 (`STRONG`), with five-timeframe confluence. Treat a closed bullish response as confirmation; bullish invalidation is below ₹1,297.00.
- Practical sell/supply area: ₹1,340.64–₹1,346.15, 69/100 (`STRONG`), with four-timeframe confluence. Treat rejection as the sell-side response; an accepted close above ₹1,349.15 invalidates that resistance thesis and becomes breakout evidence.
- Strongest historical support by absolute score is ₹1,109.96–₹1,115.71 at 70/100, but it is 15.82% away. It is therefore ranked first in historical strength but is not selected as the current decision area.
- Other ranked support: ₹1,248.89–₹1,253.69 (68/100); other ranked resistances: ₹1,607.20–₹1,612.41 (66/100) and ₹1,511.48–₹1,516.75 (58/100).

These zones are decision-support evidence, not automatic buy or sell orders. The canonical system remains `WAIT` while mandatory context is unavailable.

| Timeframe | Latest close | Trend | Structure | Key evidence |
|---|---:|---|---|---|
| M | 1277.00 | No trade | Transitional | At support |
| W | 1287.00 | Wait | Bearish | Near support |
| D | 1322.00 | Short setup | Bearish | At resistance; 1.15% from clustered S/R |
| 1H | 1322.00 | Breakout watch | Transitional | Breakout conflicts with bearish HTF bias |
| 15m | 1322.00 | No trade | Transitional | Near resistance |

## Legacy comparison levels

- Immediate observed resistance references: 1330.00–1333.00.
- Higher weekly resistance reference: 1345.90.
- Immediate observed support references: 1324.40–1325.80 intraday, then 1302.50 and 1271.00.
- Daily RSI is 55.13, ADX is 14.26, ATR(14) is 20.007, relative volume is 1.26x, EMA state is mixed and OBV is falling.
- The legacy Smart Engine independently reports BUY, 13/90 and 53% confidence. It is explicitly labeled `partial`, not actionable, because mandatory datasets are missing and it conflicts with the higher-timeframe view.

## Data notes

- Latest completed Daily, 1H, and 15m data closed on 2026-09-04 at 15:30 IST.
- The current trading day was merged from Upstox Intraday Candle V3; prior sessions came from Historical Candle V3.
- The incomplete current week/month were excluded.
- Weekly and Monthly candles were derived from Upstox Daily candles.
- Upstox corporate-action adjustment semantics are not yet verified, so Daily/Weekly/Monthly lineage is marked accordingly.
- The final regular NSE hourly candle close is normalized to 15:30 IST.
- NSE delivery, Nifty relative strength, sector relative strength, F&O context, and seasonality are unavailable in this frozen Upstox OHLCV run; the trade gate therefore remains closed.

Reproduce from the project root with:

```bash
.venv/bin/python scripts/analyze_reliance_chart_intelligence.py
```
