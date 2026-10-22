# Data recovery — 22 October 2026

All counts below refer to completed market data through **21 October 2026**.

## Applied to PostgreSQL

- Canonical daily prices: **3,693,479 rows**, 3,977 historical symbols, spanning 1 January 2016 to 21 October 2026. The current session has **3,441 symbols**.
- Provider-confirmed daily histories downloaded for the 527 current symbols initially missing all seasonality, including SME series: **271,056 inserted daily rows**, no failed or unmapped symbols. Additional REIT histories were recovered separately; inserts never replace existing good daily rows.
- Six REITs now have their available price history and 60 recent official NSE sessions checked for delivery: BAGMANE, BIRET, EMBASSY, KRT, MINDSPACE, NXST.
- Missing completed monthly observations inserted in three passes: **5,518 + 10,822 + 873 = 17,213**. Existing observations were preserved by the backfill.
- Fixed the monthly baseline: previous month's final trading close, not the penultimate day of the selected month. Incomplete endpoints are not invented.
- Official NSE reports reconciled **1,005** calendar-affected monthly entries. Six other entries could not be verified from the official endpoint reports and now have NULL returns; the original values remain in recovery audit records. Unknown returns are excluded from win-rate denominators everywhere they are read.
- **2,193 provisional current/future monthly observations** were archived out of historical seasonality. They must not be mistaken for completed monthly outcomes.
- **32,322 stock price rows on 13 declared NSE holidays** were moved recoverably to `india.price_calendar_quarantine`. No active price rows remain on those dates. Special trading sessions were retained.
- Database guards now block declared holiday price writes and current/future-month historical return writes, including writes from the previous runtime.
- F&O catch-up: **213 provider-confirmed symbols**, **426/426** symbol/timeframe pairs verified, **6,816** 15m/1h candles stored, no errors. This is underlying equity OHLCV, not manufactured futures OI.
- All 52 official index histories and memberships remain refreshed. Participation was recomputed; key sectors have full current price/delivery coverage. Historical seasonality gaps remain explicit.
- Symbol heat rebuilt: 761 successful, four short/missing placeholders skipped, zero processing failures. Heat is dated by its actual price session rather than today's wall-clock date.

## Automatic source behavior after relaunch

- NSE ingestion now accepts published RR-series REIT units.
- Missing-history recovery precedes monthly calculations in the daily pipeline. Newly listed stocks without a possible full-month baseline are explicitly skipped rather than repeatedly downloading impossible history.
- The legacy bridge no longer overwrites canonical monthly returns, including during cash-source fallback. Daily price fallback remains available.
- F&O recovery before the close uses the last completed session's historical endpoint; it cannot mark today's incomplete candles as a completed after-market batch.
- GCD reuses one stock-level delivery snapshot across its calendar windows without changing historical scores or rules.
- Data Health includes recovery audit details; all raw/derived values continue to have one canonical queryable master.

## Source limitations, not unresolved download errors

- NSE's current full report itself omits delivery for **252 of 3,441 symbols**. Current index members account for seven of those: DIACABS, E2E, HFCL, LOTUSDEV, SIGMAADV, STLTECH, TRIVENIPT. Never replace absent delivery with 0% or 100%.
- **47 current symbols** still lack a defensible completed-month baseline/end-point. They have their provider-available daily histories; most are recent listings. Do not manufacture years or a partial-month return.
- Raw official memberships still contain four DUMMY entries and two old exact symbols (HDFC and IBULHSGFIN) without a current price. Preserve the source record, but do not invent a rename/merged history or treat them as current tradable coverage.
- Six unverified monthly observations are retained as unknown, with original values archived. No SOURCE_REVIEW cases remain: 1,005 verified, six source-unpublished, four forming-month references excluded.
- The verified exchange holiday manifest covers 2026. Future-year/special-session notices must be incorporated when published; this is not a promise of calendar coverage forever.

## Activation and execution

- Migrations through `f6b8d0e2a456` are applied.
- The full annual GCD Radar recomputation completed after price-calendar cleanup. Its final three newly added REITs were included in an atomic completion pass: 3,977 symbols, 2,780 analysed, 30,068 cycle candidates, zero processing errors. Short/stale histories remain explicit.
- The user relaunched JOVADO and the live API exposed the new data-recovery fields and applied migrations. A subsequent scheduler-only fix still needs one normal `JOVADO.command` launch to copy the four corrected scripts into the protected runtime; direct runtime write access was not granted.
- No Telegram research broadcasts were sent by these standalone recovery jobs.
- Source, migration and test changes are included in the final requested GitHub commit. Actual PostgreSQL data and recovery archives are not Git artifacts and require database backup separately.

Verification: 552 backend tests passed, including twelve scheduler zsh smoke/syntax checks; database rollback-only probes confirmed both new guards reject invalid writes.
