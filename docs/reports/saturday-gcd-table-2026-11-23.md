# Saturday GCD Planner table format

Approved scope: Saturday only. Monthly Seasonality's table design and colour are deferred until the user supplies its palette. Daily Review remains deferred.

Saturday retains the GCD Cream Paper palette: background #F6F1E7, panels #FFFAF0, forest #2F7D4F, brick #C0392B, gold #B8860B and ink #2B2418.

- Wide A3 landscape PDF pages; detailed rows span the page and historical reference tables use two columns. Field text remains 7.5 pt, rather than shrinking it to force fewer pages.
- First-page summary distinguishes cycle count from unique stocks, existing priority buckets, bullish/bearish side, first/following seven calendar days and missing evidence. Daily/Weekly alignment uses only the detailed cards with those fields; historical-only cards are not assumed confirmed or failed.
- Separate Daily/Weekly and Seasonality columns. All repeated table headers retain sector context. Full-width next-check rows stay with their stock across page breaks.
- Every original stock row is retained in source order with its price, industry, direction, start/window, historical years/win/median/average, Daily/Weekly/Seasonality, Delivery/OBV/date, turnover, validation, worst-adverse/risk, next check and historical lookup command where those fields were supplied. Unknown extra evidence goes into source notes instead of being discarded. Original cluster notes are retained; duplicate Telegram headers/part numbering are presentation controls.
- No scanner/selection/calculation or schedule change. The existing Saturday 09:00 IST Telegram worker uses the table renderer. Duplicate and uncertain-delivery protections remain.
- Historical preview: 21 November planner, 20 November source, 1,501 cycle rows / 1,244 unique stocks. All 13,447 component-field checks against the PDF text passed. Final PDF has 29 wide pages versus the earlier 48 A4 portrait card pages (page sizes differ); every final page was rendered and visually inspected. This preview is not a new current-session alert.
- A versioned `gcd-table-v1` media manifest prevents old prepared card PDFs from silently masquerading as the new table format.
