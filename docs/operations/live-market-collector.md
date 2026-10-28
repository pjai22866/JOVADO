# Local live market collector

The desktop launcher enables one shared collector inside the API. A PostgreSQL transaction advisory lease prevents a second API process from opening another collector. The official Upstox V3 feed uses CA and hostname verification; the SDK supplies protobuf decoding only.

## Home questions

- **Market mood:** aligned, timestamped Nifty, covered stock breadth and sector moves.
- **Sector interest:** same-session performance vs Nifty, covered members advancing/declining and above VWAP. Member ranks are price moves, not weighted contributions.
- **Stock participation:** price/VWAP/relative strength plus at least 1.5× same-minute historical volume. Shared completed Delivery/OBV evidence stays separately dated. Accumulation/distribution labels describe evidence, not ownership.
- **Watchlist changes:** two distinct provider observations confirm changes; repeated quotes cannot confirm them, and gaps over 90 seconds reset the baseline. Recent changes are persisted for the existing Telegram monitor, personal destination only, with a 15-minute cooldown and delivery deduplication.
- **Risk:** conflicts and coverage gaps alongside the existing dated official announcements/calendar. Missing event coverage is not a claim that no events exist.

## Work budget

One connection subscribes to at most 1,400 instruments: indices, nearest active stock futures and priority cash stocks. At most 900 are full feeds (current plan normally about 765); remaining subscribed cash instruments use LTPC. Other mapped quotes use batched REST fallback at most once per minute per instrument. Watchlist subscription changes are checked every 15 minutes. The browser reads the shared projection every five seconds; this is not a tick terminal.

The collector samples whole API process CPU and peak RSS. Three samples above 35% of one CPU core or 900 MB peak RSS pause historical catch-up and slow projection work to 30 seconds. Six samples below 28% CPU and 800 MB restore balanced operation. While conserving, three samples below 32% CPU and 800 MB permit one history request per 120 seconds. An individual sample above the 35% / 900 MB limit pauses history immediately. This avoids indefinitely starving history under a stable moderate live workload. This is a workload guard, not a temperature control or hard operating-system CPU limit. Existing TAOS/other apps are outside this measurement.

The NSE collector follows the verified NSE session. Global snapshots continue on their independent refresh schedule. Login expiry, disconnected feeds and old provider times never become fresh through polling. Outside NSE hours Home retains its separately labelled dated closing review.

## History

Actual closed provider I1 bars are inserted in batches into `india.intraday_candles`; no candles are synthesized from scattered ticks. Minute bars include at most the priority 500 full-feed cash instruments. Index/breadth observations are saved once per minute and restored for the current session after API restart. They do not reconstruct missing intraday periods.

A resumable catch-up queue covers the 150 highest-turnover saved stocks, with watchlist stocks first and any extra watchlist members included. Balanced mode makes one request per 45 seconds, conserving mode at most one per 120 seconds with stable headroom. Each request imports up to 14 calendar days of real closed minute bars. Empty/invalid history fails; failed symbols receive one bounded retry. Progress survives restart in `india.live_collector_state`. The initial queue needs about two hours of eligible balanced processing time, longer in slow/paused mode, and grows RVOL coverage gradually. Home shows the queue status, pause reason, failed count, last progress and next eligible attempt; it does not promise a fixed completion time. At least five complete historical sessions are required; missing volume history never passes confirmation.

No old research or daily history is deleted. Review long-term database disk usage separately as minute history grows. The Mac must remain awake with Docker/API running and an active broker login. An alternative always-on machine remains a separate hosting decision.

## Operations

Normal activation: run `STOP_JOVADO.command`, then `JOVADO.command`. Migrations run before the collector. `JOVADO_LIVE_COLLECTOR_ENABLED=1` enables the collector; unset/default leaves it off for tests and standalone API usage. Home's “Collector & Mac workload” disclosure shows current state and catch-up progress.

Verification does not send Telegram messages. Existing scheduled Telegram passes can reuse `/api/home/live` when its provider times are valid; they retain their established direct snapshot fallback if the API is absent. Personal watchlist pressure messages require fresh same-session persisted evidence.

## Coverage and payload efficiency

The cash identity refresh now includes the latest saved price universe, not just pre-existing symbol-reference rows. Exact, unambiguous Upstox `NSE_EQ` identities cover allowed cash series EQ/BE/BZ/SM/ST/SZ/IV/RR/IT; debt and government securities are excluded. Missing reference rows are created only from validated provider records. Listing dates are never fabricated. The daily collector refresh is independent of whether Telegram commands are used.

Coverage reasons are mutually exclusive: current, unmapped, ambiguous mapping, no returned quote, invalid price/reference, unverified time, previous-session trade, or last trade older than five minutes. A stale trade is not assumed to be a broken feed or a fresh unchanged price. Mapping does not imply liquidity; the existing liquid-ranking and five-session RVOL checks remain separate. The universe may include stored cash units such as ETFs/trusts/rights and SME securities, rather than only large-cap shares.

The stream decoder extracts the needed protobuf fields directly and does not render unused depth/Greeks to JSON. A synthetic parity benchmark (same six-feed frame, 3,000 decodes) measured 0.510s for the prior full JSON projection and 0.146s for the selected projection, about 71% less decoder work; this is not a measured reduction in whole-Mac CPU or temperature. Full REST cache records are also reduced to fields actually consumed. Browser responses omit the duplicate stock lookup map while retaining the entire stock array and preserving the internal map for F&O/member services. An actual snapshot measured about 45% fewer JSON bytes after this change.

## Combined research checklist and calendar

The Home checklist combines validated sector context, covered-liquid participation counts, recent confirmed watchlist changes, verified F&O groups, and separately refreshed event context. Every input retains its session/date eligibility. It does not produce a trade instruction. Evidence and coverage examples remain expandable.

The Federal Reserve's official FOMC meeting calendar supplies published date ranges, including an ongoing meeting. Date-only ranges remain date-only in the UI; no release hour is inferred. BLS HTTP failures remain visible and are not hidden by Fed calendar availability. This is incomplete macro/news coverage.

For verification builds, copy the frontend into a temporary directory and build there. Do not overwrite the live production `frontend/build` while a running Next server is using it.
