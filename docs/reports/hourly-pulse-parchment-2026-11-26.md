# Hourly Pulse — Parchment Sepia, 26 November 2026

Approved two-page image renderer is now used by the existing `deliver_report` Telegram album flow. Palette: #F1E8D5 / #FAF4E4 / #4A7C3F / #A8442A / #8B5E34 / #33291A. Blue/amber provide secondary positioning-category labels.

Page 1: market bias with existing reasons, Nifty/Bank, breadth and volume coverage, real session/hour OHLC candles, dated prior-day H/L/C, major indices, 17-sector tiles without repeated pp suffix, available saved leadership trail, combined cash/futures movers with distinct returns, list-change counts, opening range/gap/GIFT and dated institutional flows.

Page 2: existing filtered F&O groups/counts, selected stock highlights, sector divergence, volume standouts, summary-first option cards, watch levels with signed distance (never assume put strike is below spot), PCR/expiry/ATM/futures/max-pain/totals, matched hourly OI and strongest strike additions AND reductions, concise existing-factor market story.

Snapshots and calculations, source logic, filters, thresholds, report timing, recipient policy and delivery deduplication are unchanged. Leadership history is extracted only from actual saved hourly reports; missing snapshots are not invented. The approved compact presentation selects highlights; original snapshot retains full evidence and lists. It is not a complete listing of every saved field/row. Previous-session hourly candle continuity is NOT implemented by this presentation change; current cards show verified session/latest-hour candles and prior-day daily levels. This needs a separately validated historical-reference data extension.

Verification: 52 targeted tests passed. Both 1500×1620 pages rendered and visually reviewed using archived 25 November 2026 15:15 data, not today's/live data. Runtime copies matched source, backend health passed after restart. No test/replay Telegram sent; existing subsequent scheduled deliveries use new renderer. No Git commit/push requested in this change.

## Follow-up from actual 26 November 10:15 Telegram report

Sector primary value now shows the index's own latest-hour return (%), with previous-close day return and existing 10:15 context retained underneath; Nifty-relative difference remains secondary. First-hour 10:15 references say baseline starts rather than implying missing comparisons. Option cards add plain-language observed strike activity and presentation-only below-spot Put-OI / above-spot Call-OI concentration watches using existing validated strikes. Max Put OI above spot is explicitly not called below-price support. Distant concentrations are flagged as not establishing nearby support/resistance. No buying/writing direction inferred from OI alone. Both album PNGs confirmed 1500×1620 using actual archived 26 November 10:15 snapshot; 53 relevant tests passed, including above-spot-put and missing-below-spot cases. Telegram resizing/display on client remains client-controlled.
