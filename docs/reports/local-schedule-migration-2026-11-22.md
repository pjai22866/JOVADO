# TradON local report schedules — 22 November 2026

The two remaining Codex tasks are migrated to the same local macOS runtime and PostgreSQL worker locks as Delivery Radar. Codex does not need to be open. The Mac must be awake, logged in and online; Docker/database and source feeds must be available.

| Report | Local schedule (IST) | Delivery |
|---|---|---|
| Daily Closing PDF | Trading days 20:45; pending-data checks 20:55 and 21:10 | Existing enabled Market Pulse Telegram recipients; same `daily-closing-pdf:SESSION` ledger as the earlier manual bridge |
| Delivery Rotation & Radar | Trading days 21:00; existing pending-data retries unchanged | Existing Market Pulse recipients |
| GCD Monthly Performance | Last calendar day 21:15; catch-up checks on days 1–3 at 21:15 | Download from Alerts → Automatic reports; no Telegram send, matching the former Codex task |

## Validation and behavior

- Official NSE session calendar; no previous close labelled as today's report. Closing requires same-session usable Home cash, an official dated cash original, and at least 100 matching Home/official closes.
- Official F&O files are parsed with the existing strict whole-file validator. Futures compare the identical contract with the previous exchange session. Options use the shared nearest-expiry OI calculations. No live/OI guesses from price-only data.
- Approved navy reference SHA-256: `a5b602e88387d69522068e4648d63f666223662731e61913933bf48f13e882b4`. All three renderer pages are visually checked before a renderer-hash approval is installed. This approves the deterministic renderer, not a claim of future human review. Changed renderers or cached-document hashes block delivery until reviewed.
- Every approved section is retained; unverified data stays Pending. Fixed ranked sections explicitly use top 7 delivery, top 6 volume, top 6 three-session trends, top 4 delivery watch candidates and top 3 OI strikes per side. Delivery excludes T2T and unevaluated settlement histories.
- GCD counts only successful deliveries and exact recovered cycle snapshots. Deduplication is symbol + cycle ID + calendar anchor across Quick/Focus and recipients. Canonical dated prices independently verify outcome entry/exit closes. Raw price return and direction-aligned return remain separate; open, pending and unrecoverable records are excluded from completed denominators.
- November provisional recovery: 34 exact cycle rows and 14 unrecoverable legacy events. This is explicitly incomplete recovery, not the entire month's unique-stock count or a count of losing trades. Final counts are generated at month end.
- Output under `~/Library/Application Support/JOVADO/runtime/reports`; Alerts exposes bounded PDF/CSV/image downloads, never arbitrary paths or secrets. Historical previews are excluded from the report catalog.
- No test Telegram messages are sent during installation. Loaded schedules and read-only dry runs verify installation; they are not delivery proof. Delivery history remains the authority for actual send status.

Install after deployment and visual QA with `scripts/install_report_schedules.py`. The legacy manual PDF bridge remains available; both paths share the same delivery key, so the migration does not create a second independent send path.
