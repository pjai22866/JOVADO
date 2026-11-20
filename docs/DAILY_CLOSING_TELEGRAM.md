# TradON Daily Closing PDF delivery

The existing Codex heartbeat `jovado-daily-closing-pdf` runs at 20:45 Asia/Kolkata. It prepares the current completed NSE session's PDF, retries core cash availability around 20:55 if necessary, visually checks every page against the approved 16 November navy compact reference, and delivers the PDF through the existing Market Pulse Telegram policy. There is no additional LaunchAgent or second report schedule.

## Approved presentation

Use the three-page reference at:
`/Users/jaimin/.codex/visualizations/2026/09/02/01a06088-1538-7c91-835c-8c377c2f6f99/output/pdf/JOVADO_Daily_Closing_16Nov2026_navy_compact.pdf`

The 17/18 November paragraph-panel reports are not approved layout templates. Preserve summary cards, candles, table headers, section order and the two-column navy arrangement. Pending feeds remain in their original fields. The delivery bridge cannot judge visual fidelity: the operator must render and compare all three pages before attesting approval.

## Delivery bridge

Run from `/Users/jaimin/Documents/Codex/2026-09-04/jovado` after the visual check:

```sh
PYTHONPATH=backend .venv/bin/python -m app.services.daily_closing_delivery \
  --session YYYY-MM-DD \
  --pdf /Users/jaimin/Documents/Codex/2026-09-02/jovado/outputs/daily-closing/TradON_Daily_Closing_DDMonYYYY_navy.pdf \
  --approve-layout --send
```

Without `--send`, the bridge only checks readiness. `--approve-layout` records the actual completed visual check and binds it to the current PDF SHA-256, reference SHA-256, session and layout version. A modified PDF requires another genuine visual check. The PDF must have exactly three pages, and every page must contain the session date and TradON. Weekends/holidays, stale sessions and unapproved PDFs are rejected.

The Telegram Bot API uses `sendDocument`, retaining the PDF rather than converting it to a photo. Enabled personal/group destinations come from the existing Market Pulse policy. Tokens and chat IDs are never printed. No recipient settings are changed.

The PostgreSQL delivery event `daily-closing-pdf:YYYY-MM-DD` is unique per recipient. SENT deliveries are skipped. Definitely failed attempts can retry with the same key. SENDING and UNKNOWN require manual outcome review; automatic resend could create duplicates. `DELIVERED` is returned only when every eligible recipient has a confirmed SENT row. Do not assume all `skipped` outcomes were successful.

Source files are used directly by the Codex automation; a website launcher restart is not required for this bridge. The separate Daily Review text message is unchanged. The nightly Mac/Codex session and network must be available for this existing heartbeat to execute.
