# F&O activity tracker

The existing `/fno` page now provides four sections: Activity tracker, Live / closing positioning, Ban & MWPL, and Options & research. Existing website theme tokens are shared with the tracker. All source-covered stocks remain available in the default all-stock list and heatmap, including Pending records.

## Completed-session evidence

- Same-contract futures windows: 5, 10 and 20 trading sessions, requiring every reference close from the verified NSE calendar. Each expiry is independent; no stitched futures returns.
- Sign-based long buildup, short buildup, short covering and long unwinding, plus matching-session counts and last-three-session descriptions. No materiality/liquidity gates or automatic trade calls.
- Cash return minus Nifty / named sector return over matching sessions, in percentage points. Full-universe relative-strength rank and prior-close 5D rank change.
- Canonical weighted delivery and OBV, dated separately. Same-calendar-month history excludes the current month.
- Stored GCD cycles: elapsed UPCOMING anchors rejected; ACTIVE requires verified end date. Missing/unverified boundaries remain explicit.
- Completed options archive: matched symbol, expiry, strike and option side for prior-session OI changes. All available rows selectable by expiry and sortable by existing OI or absolute change.

## API

`GET /api/home/fno-tracker` selects the newest common completed cash, futures and official-index reference no later than the completed-session cutoff. Projection cache expires after five minutes and changes key when the reference date advances.

`GET /api/home/fno-tracker/options?symbol=PNB&session=2026-11-19` validates symbol, completed date and futures eligibility. No Telegram or order side effects.

## Verified snapshot and limitations

On 20 November 2026, reference 19 November contained 218 stocks and 649 futures expiry contracts. The missing official 6 November archive was validated and imported (40,471 rows). After recovery, 5D coverage was 649 READY; 10D 645 READY / 4 Pending; 20D 420 READY / 229 Pending. Missing history and zero baseline OI are not treated as non-matches.

Live stock option-chain collection, durable intraday option comparisons, source-unit/lot-size normalisation and materiality/liquidity gates remain pending. Existing live positioning stays in its own section. New tracker Telegram wiring is intentionally deferred at Jaimin's request.

## Validation

70 targeted backend tests and 5 frontend tests passed; TypeScript and the production web build passed. Browser verification covered the 218-row list, 20D selection, sub-section navigation, existing theme, stock/expiry selection and dated option records. This is targeted validation, not a claim that the entire project has no defects.

Generated snapshots/images remain local under `outputs/fno-tracker/`; source services, renderer and UI are tracked.
