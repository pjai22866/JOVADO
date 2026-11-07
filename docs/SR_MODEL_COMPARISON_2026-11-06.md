# S/R model comparison — 6 November 2026

**નિર્ણય: હાલ replacement ન કરવું.** Guardeerના તપાસેલા ભાગો બધા timeframesમાં સતત વધુ અસરકારક સાબિત થયા નથી. આ એક મર્યાદિત offline comparison છે; આખા Guardeerની TradingView output parity અથવા trading profitabilityની ચકાસણી નથી.

## શું સરખાવ્યું

- TCS, RELIANCE, HDFCBANK, INFY, IRCONના અગાઉથી સાચવેલા canonical snapshots; પાંચ timeframes, કુલ 25 input series. Monthlyમાં પૂરતા forward observations નહોતા, એટલે તેની effectivenessનું પરિણામ નથી.
- હાલનું production closing-zone engine unchanged. Guardeerમાંથી High/Low range અને Internal 5/5 pivotsના અલગ research adapters. Order blocks, EMA dashboard અને FVG આ S/R પરીક્ષણમાં સામેલ નથી.
- Source file, study and frozen input hashes comparison.jsonમાં નોંધેલા છે. કોઈ app calculation, UI, runtime, scanner, download, order અથવા Telegramમાં ફેરફાર નથી.
- જૂના dataના પ્રથમ 60% context/development, પછી 20% validation, છેલ્લાં 20% holdout. દરેક observationમાં તે સમય સુધીની confirmed candles જ; પરિણામ segmentની બહાર નહીં. આ પહેલેથી ઉપલબ્ધ પાંચ stocks છે, નવો સ્વતંત્ર stock universe નથી.

## સરખામણીનો નિયમ

દર પાંચ candles પછી પહેલાંથી ઉપલબ્ધ nearest support/resistance જોવાયા. ભાવથી ત્રણ causal mean-true-rangeની અંદરના levels જ લીધા. પછીની 20 candlesમાં પ્રથમ touch શોધ્યો. Touch પછીની 10 candlesમાં અનુકૂળ zone edgeથી ઓછામાં ઓછા એક mean-true-range દૂર CLOSE આવે તે reaction; સામેની edgeથી 0.15 mean-true-range પાર CLOSE આવે તે break. Touch candleના favourable spikeને reaction ગણ્યો નથી; adverse close ગણ્યો છે. Gapમાં આખો zone કૂદી જવો અલગ outcome છે. અધૂરા future windows censored છે. દરેક exact level/roleને segmentમાં એક પ્રયાસ.

**આ reaction rate છે; trade entry/SL/target, fills, costs અથવા profitનો win rate નથી.** Different પદ્ધતિઓ અલગ levels/times પસંદ કરે છે, એટલે આ paired same-touch experiment પણ નથી.

## RAW-marked intraday holdout (1H + 15m)

આ subset daily/weekly/monthlyના UNKNOWN adjustment markerને દૂર રાખે છે; RAW marker હોવો પણ સંપૂર્ણ corporate-action/session equivalenceનો પુરાવો નથી.

| Method | Completed touches | Qualifying reactions | Reaction rate |
|---|---:|---:|---:|
| JOVADO closing zones | 27 | 13 | 48.15% |
| Guardeer HL50 line (confirmed-bar excerpt) | 25 | 6 | 24.0% |
| Guardeer HL50 + experimental band | 24 | 7 | 29.17% |
| Guardeer internal 5/5 pivot adapter | 53 | 11 | 20.75% |

## Holdout by timeframe

The following includes UNKNOWN adjustment-basis daily/weekly inputs; interpret as provisional diagnostics, not production-validation evidence. Each cell is qualifying close reaction / completed touches.

| Timeframe | JOVADO | HL50 line | HL50 band adapter | Pivot5 adapter |
|---|---:|---:|---:|---:|
| M | Insufficient | Insufficient | Insufficient | Insufficient |
| W | 6/19 | 4/14 | 3/12 | 3/21 |
| D | 17/52 | 16/50 | 23/51 | 19/85 |
| 1H | 7/13 | 4/11 | 5/11 | 4/24 |
| 15m | 6/14 | 2/14 | 2/13 | 7/29 |

## Findings and limits

- The original High/Low range updates its extreme with new candles. We froze its then-visible levels for evaluation rather than reusing the final redrawn range. It is not the same object as a fixed multi-touch support zone.
- The experimental band changes touch/break probability; it is not the unmodified uploaded indicator. In Daily holdout it had 23/51 reactions versus JOVADO 17/52, while intraday did not show that advantage. Nine fixed reaction-threshold/horizon combinations are included in the JSON; ordering varies.
- Monthly cannot support an effectiveness verdict from these data. The default 50/50 structure pivot needs 101 bars, but the separate zhl(50) range detector examines an origin and the next 50 bars; the previous blanket 101-bar statement does not apply to every Guardeer component.
- UNKNOWN historical adjustment modes, retrospective provider revisions, short intraday histories, five-stock selection, correlated/overlapping observations and missing external parity prevent a trusted replacement claim. Chronological processing is causal relative to the supplied candles; it does not prove that historical data revisions were available in real time.
- Descriptive Wilson intervals in JSON are not significance claims: repeated/overlapping samples are not independent. No stock picking, profitability, or superiority guarantee.
- Nearby coverage and zone count are not quality measures on their own. The pivot adapter produced more nearby readings but more close breaks under this protocol.
- All 2,712 evaluation records passed availability, forward-touch, segment-end and distance invariants. Seven study checks plus nine existing simple-S/R checks passed (16 tests).

## Before a replacement

1. Verify corporate-action adjustment and session boundaries; expand independently selected stocks and Monthly history.
2. Confirm source excerpt values in TradingView using the exact revision/settings and identical inputs. Evaluate corrected confirmed-bar behaviour separately from original repainting behaviour.
3. Require at least 30 completed holdout touches per model per needed timeframe, from at least three stocks, then examine per-stock consistency and clustered uncertainty. The sample gate fails in 16 of the 20 model/timeframe groups here.
4. Add a frozen forward paper study. Include zone age, distance from the common current reference price, last test and timeframe provenance in a future UI proposal.
5. Choose a method or justified combination after those checks. Do not reorder Monthly/Weekly levels merely for visual hierarchy; disclose each source period and role instead.

## Evidence

- `comparison.json`: protocol, source hashes, per-timeframe summaries, gates, nine sensitivity settings.
- `events.json`: frozen issued levels and subsequent outcomes.
- `observations.json`: availability and nearby coverage, including observations with no selected level.
- Study implementation: `scripts/compare_sr_models.py` (offline only).
- Official reference: https://www.tradingview.com/pine-script-docs/concepts/repainting/ and https://www.tradingview.com/support/solutions/43000589195-pivot-points-high-low/
