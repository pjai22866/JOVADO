# Delivery calculation standardization — 21 November 2026

Approved scope: replace inconsistent delivery averages across shared research and scanner consumers, preserve thresholds and report fields, and expose missing session coverage rather than substituting older observations.

## Calculation contract

- Session percentage remains the published delivery percentage.
- Rolling percentage is `100 × sum(deliverable shares) / sum(traded shares)`.
- Exact NSE delivery quantity takes precedence. Where only valid percentage and volume exist, quantity is estimated and source metadata identifies that fallback.
- Rolling 5/10/15/20/21-session research averages include the signal session. Scanner reference windows and session-versus-20D baselines exclude the signal session.
- Recent 5D versus preceding 15D uses disjoint windows. The separately named inclusive 5D/20D context remains available; its thresholds are unchanged.
- Windows follow fixed regular NSE session slots. Missing symbol/session data is not replaced with an older date. Missing percentage is not treated as zero in weekly/monthly aggregation.
- Quantity averages are shares per session, separate from percentage averages.

## Verification

93 targeted tests passed, covering delivery snapshot, screener, GCD, weekly resampling, F&O tracker, Seasonality, Telegram queries, Index participation, Home maps and GFS. Production frontend build passed.

Independent arithmetic from stored NSE quantity and volume, source session 2026-11-20:

| Symbol | Inclusive 5D % | Inclusive 15D % | Inclusive 20D % | Prior 20D % |
|---|---:|---:|---:|---:|
| RELIANCE | 51.85 | 53.67 | 52.37 | 51.80 |
| PNB | 35.69 | 40.69 | 41.47 | 42.65 |
| HDFCBANK | 62.20 | 62.99 | 61.23 | 60.90 |

The running Research API returned matching results. Research, Scan, F&O and Seasonality page routes returned HTTP 200. This verifies the calculation against stored NSE inputs; it is not a fresh external StockeZee parity audit.

Current-session derived data refresh: Index participation 52 indices (32 complete, 20 partial); symbol heat 763 total, 761 updated, two skipped, no failures. Partial coverage remains explicit. GCD delivery participation and confirmation refreshed for 2,112 current-batch symbols / 30,705 cycles. Historical cycles, win rates, stages and ranking were preserved; only the derived participation evidence and its confirmation changed. The broader cycle rescan was stopped before its atomic save and replaced with this scoped refresh.

No raw NSE prices, scanner thresholds or Telegram schedules were changed. No manual Telegram messages were sent. Historical audit documents and prior session batches were retained.

## Completion of remaining consumers and T2T — 21 November 2026

- Legacy Verdict, Smart Signal Engine, pullback delivery context, InstitutionalScore quantity context, Pattern Alerts, Breakout/Retracement, Candle Similarity, Research v2 supplemental bridge and canonical delivery context now use weighted percentage / exact-quantity precedence. The canonical bridge previously omitted the stored exact quantity; it now carries it and the dated settlement series.
- Dated `india.prices.series` added by reversible migration `51a7c2d9e806`. Official bhavcopy dates were validated before backfilling the 21 regular sessions from 22 October through 20 November 2026. All 21 archives were available. No OHLCV or published delivery values were rewritten by this backfill.
- Latest-session series coverage: EQ 2,760; BE 187; BZ 33; SM 399; ST 82; IV 15; RR 6. T2T is identified from official BE/BZ/ST/SZ series, never inferred from a 100% reading.
- Percentage-based accumulation/shock confirmation does not apply to T2T. Comparable T2T quantity/volume observations remain available when NSE publishes sufficient inputs. Mixed EQ/T2T windows are Pending, rather than spliced into misleading baselines.
- Real examples checked: RELIANCE and PNB (normal); HFCL, DHARAN and STLTECH (T2T); 21STCENMGM, 3IINFOLTD and AARTISURF (series transitions). Some T2T files have no delivery percentage or deliverable quantity: these stay unavailable, not synthetic 100%; current volume remains usable and dated separately from the last published delivery observation.
- Research broker lookup previously resolved only EQ instruments and returned a false “No data” page for HFCL. It now reuses the existing exact, ambiguity-safe cash identity mapping, including T2T and SME instruments.
- Smart verdict cache is versioned to reject obsolete calculations, and recomputations use the source candle's session date. Pattern Alert records from the earlier calculation remain accessible in a separate historical-reference panel.
- Refreshed current derived data: 52 Index summaries (32 complete / 20 partial), 761 of 763 symbol heat rows (two skipped, no failures), 80 Pattern Alerts from 88 qualifying stocks (eight had no usable analogy, no failures), and GCD participation/confirmation for 2,112 symbols / 30,705 cycles. Historical GCD cycles, outcomes, win rates, stages and ranks were preserved.
- Validation: 444 tests covering Research v2, chart acquisition, NSE ingestion and new delivery/T2T cases; another 81 targeted consumer tests passed. Production frontend build succeeded. HTTP checks validated normal, T2T and settlement-transition APIs, including strict JSON serialization of missing values. Chrome verified that HFCL's Research page opens and shows its T2T restrictions.

Known data limits: prior calendar years without a verified exchange-calendar manifest retain historical observed rows in legacy similarity research; current fixed-window checks use the verified 2026 calendar. Older missing dated series are not reconstructed from today's classification. These data limits do not justify fabricated data or an assertion that historical vendor screeners match.

Telegram timing, report themes and alert schedules were not changed. No manual Telegram messages or orders were sent. The implementation changes have not been committed/pushed in this task.

Final combined regression run: **525 passed**. The live canonical Research endpoint and shared NSE snapshot agreed on prior-20D delivery percentage for RELIANCE (51.8043%) and PNB (42.6512%); HFCL returned BE/T2T with percentage confirmation unavailable. Current NSE volume remains available for HFCL (1.18×) without reusing its September delivery date. Browser verification confirmed the corrected current-volume summary, explicit T2T headline, non-applicable percentage signal and separate volume/OBV versus last-published-delivery dates. Unknown current settlement metadata now leaves active percentage-strength confirmation Pending rather than assuming EQ.
